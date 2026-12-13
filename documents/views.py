from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from .models import DocumentTemplate, FormSubmission, SubmissionAttachment, SubmissionAuditLog, Programme
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied
from django.db.models import Q, Value
from django.db.models.functions import Concat
from .ai_utils import perform_semantic_search, auto_classify_submission
from django.utils import timezone
from datetime import timedelta
from django.http import JsonResponse
from .strategies import get_form_strategy

def login_view(request):
    if request.user.is_authenticated:
        return redirect('student_dashboard')
        
    form = AuthenticationForm()
    entered_id = '' 
    
    if request.method == 'POST':
        entered_id = request.POST.get('university_id', '')
        post_data = request.POST.copy()
        
        if 'university_id' in post_data:
            post_data['username'] = post_data['university_id']
            
        form = AuthenticationForm(request, data=post_data)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            
            # Role-based routing
            if user.role == 'admin':
                return redirect('admin_dashboard')
            elif user.role == 'pl':
                return redirect('programme_leader_dashboard')
            else:
                return redirect('student_dashboard')
        else:
            print("LOGIN FAILED:", form.errors)
            
    return render(request, 'login.html', {
        'form': form,
        'entered_id': entered_id 
    }) 

def logout_view(request):
    logout(request)
    return redirect('login_view')

@login_required
def student_dashboard(request):
    # Fetch all active templates for the selection menu
    templates = DocumentTemplate.objects.filter(is_locked=False)
    
    seven_days_ago = timezone.now() - timedelta(days=7)
    
    # Active requests ordered by the update date 
    active_submissions = FormSubmission.objects.filter(
        submitter=request.user,
        workflow_status__in=['PENDING', 'ACTION_REQUIRED']
    ).order_by('-date_updated')

    completed_submissions = FormSubmission.objects.filter(
        submitter=request.user,
        workflow_status__in=['APPROVED', 'REJECTED'],
        date_updated__gte=seven_days_ago 
    ).order_by('-date_updated') 

    context = {
        'templates': templates,
        'active_submissions': active_submissions,
        'completed_submissions': completed_submissions,
    }
    return render(request, 'student_dashboard.html', context)

from .models import DocumentTemplate, FormSubmission, SubmissionAttachment, Programme 

@login_required
def upload_document(request, template_id):
    template = get_object_or_404(DocumentTemplate, id=template_id)
    
    if request.method == 'POST':
        # Create the Master FormSubmission Record
        submission = FormSubmission.objects.create(
            submitter=request.user,
            template=template,
            workflow_status='PENDING',
            student_signature=request.POST.get('student_signature', '') 
        )
        
        # Handle Supporting Document Uploads
        if 'supporting_document' in request.FILES:
            for f in request.FILES.getlist('supporting_document'):
                SubmissionAttachment.objects.create(
                    submission=submission,
                    file=f
                )
            
        # Factory gets the Strategy
        strategy = get_form_strategy(template.title)
        
        # Strategy dynamically handles all database saving/creation
        strategy.process_submission(request, submission)

        try:
            auto_classify_submission(submission)
        except Exception as e:
            print(f"AI Classification failed on creation: {e}")
        
        messages.success(request, f"Your {template.title} has been submitted successfully.")
        return redirect('student_dashboard')
        
    all_programmes = Programme.objects.all().order_by('name')
    
    # Strategy handles any specific context needed for a blank form
    strategy = get_form_strategy(template.title)
    form_specific_context = strategy.get_view_context(None) 
        
    context = {
        'template': template,
        'programmes': all_programmes,
        **form_specific_context
    }
    return render(request, 'upload_document.html', context)

@login_required
def student_submissions(request):
    # Fetch all submissions for the logged in student
    submissions = FormSubmission.objects.filter(
        submitter=request.user
    ).order_by('-date_submitted')

    context = {
        'recent_submissions': submissions, 
    }
    return render(request, 'student_submissions.html', context)

@login_required
def view_submission(request, submission_id):
    # Fetch the submission using the ID
    submission = get_object_or_404(FormSubmission, id=submission_id)
    
    # Check if the user is authorised to view this document
    is_owner = submission.submitter == request.user
    
    is_pl = request.user.role == 'pl'
    is_admin = request.user.role == 'admin' or request.user.is_superuser
    
    if not (is_owner or is_pl or is_admin):
        raise PermissionDenied("You do not have permission to view this submission.")

    # PL can only view forms from their assigned programme
    if is_pl and not request.user.is_superuser:
        student_prog = submission.submitter.student_profile.programme
        pl_prog = getattr(request.user, 'pl_profile', None) 
        
        if pl_prog and pl_prog.programme != student_prog:
            raise PermissionDenied("This student belongs to a different programme.")

    # Admin can only view forms from their assigned school
    if request.user.role == 'admin' and not request.user.is_superuser:
        student_school = submission.submitter.student_profile.programme.school
        admin_prof = getattr(request.user, 'admin_profile', None)
        
        if admin_prof and admin_prof.school != student_school:
            raise PermissionDenied("This student belongs to a different school.")
            
    # Factory gets the correct Strategy
    strategy = get_form_strategy(submission.template.title)
    
    # Let the Strategy fetch the 1-to-1 data
    specific_data = strategy.get_specific_data(submission)
    
    # Let the Strategy fetch any extra 1-to-many context 
    form_specific_context = strategy.get_view_context(submission)
    
    # Fetch the audit history 
    pl_log = None
    if submission.workflow_status in ['APPROVED', 'REJECTED']:
        pl_log = SubmissionAuditLog.objects.filter(
            submission=submission
        ).order_by('-action_date').first()

    context = {
        'submission': submission,
        'specific_data': specific_data,
        'pl_log': pl_log,
        
        **form_specific_context
    }
    
    return render(request, 'view_submission.html', context)

@login_required
def process_submission(request, submission_id):
    if request.method == 'POST':
        submission = get_object_or_404(FormSubmission, id=submission_id)
        
        # Ensure only a Programme Leader can process this
        if request.user.role != 'pl':
            raise PermissionDenied("Only Programme Leaders can authorise submissions.")

        # Extract data from the PL Action Panel form
        action = request.POST.get('action')
        remarks = request.POST.get('pl_remarks', '').strip()
        signature_base64 = request.POST.get('pl_signature', '')

        # Fallback backend validation: ensure remarks exist if returning to student
        if action == 'ACTION_REQUIRED' and not remarks:
            messages.error(request, "You must provide remarks when returning a document to the student.")
            return redirect('view_submission', submission_id=submission_id)

        # Update the master submission status
        if action == 'APPROVE':
            submission.workflow_status = 'APPROVED'
            messages.success(request, f"Submission {submission.id} has been approved.")
        elif action == 'OVERRIDE':
            submission.workflow_status = 'APPROVED'
            messages.success(request, f"Submission {submission.id} AI anomaly overridden and approved.")
        elif action == 'ACTION_REQUIRED':
            submission.workflow_status = 'ACTION_REQUIRED'
            messages.warning(request, f"Submission {submission.id} returned to student for corrections.")
        elif action == 'REJECT':
            submission.workflow_status = 'REJECTED'
            messages.error(request, f"Submission {submission.id} has been rejected.")
        
        submission.save()

        # Save the signature and remarks permanently in the audit log
        SubmissionAuditLog.objects.create(
            submission=submission,
            action_by=request.user,
            action_taken=action,
            remarks=remarks,
            signature_data=signature_base64  
        )

        # Redirect the PL back to their dashboard queue
        return redirect('programme_leader_dashboard')

    return redirect('view_submission', submission_id=submission_id)

@login_required
def programme_leader_dashboard(request):
    # Fetch submissions that are pending Programme Leader endorsement
    pending_submissions = FormSubmission.objects.filter(
        workflow_status='PENDING'
    ).order_by('-date_submitted')
    
    # Count the pending items for the dashboard badge
    pending_count = pending_submissions.count()

    # Fetch recently processed submissions for the history table
    processed_submissions = FormSubmission.objects.filter(
        workflow_status__in=['APPROVED', 'REJECTED']
    ).order_by('-date_submitted')[:15] # Limits history to the 15 most recent

    anomaly_count = FormSubmission.objects.filter(
        has_anomaly=True, 
        workflow_status='PENDING'
    ).count()

    context = {
        'pending_submissions': pending_submissions,
        'pending_count': pending_count,
        'processed_submissions': processed_submissions,
        'anomaly_count': anomaly_count,
    }
    return render(request, 'programme_leader_dashboard.html', context)

@login_required
def admin_dashboard(request):
    # Superusers get to see everything across all schools
    if request.user.is_superuser:
        school_submissions = FormSubmission.objects.all().order_by('-date_submitted')
    
    # Regular admins only see documents for their specific school
    else:
        admin_prof = getattr(request.user, 'admin_profile', None)
        
        if admin_prof and admin_prof.school:
            school_submissions = FormSubmission.objects.filter(
                submitter__student_profile__programme__school=admin_prof.school
            ).order_by('-date_submitted')
        else:
            # Fallback if a staff member somehow has no profile or school assigned
            school_submissions = FormSubmission.objects.none()

    context = {
        'pending_docs': school_submissions,
    }
    return render(request, 'admin_dashboard.html', context)

@login_required
def pl_anomalies(request):
    # Ensure only PLs can access this dashboard
    if request.user.role != 'pl':
        raise PermissionDenied("Only Programme Leaders can access the Anomaly Control Centre.")

    # Fetch documents that are flagged by AI and are currently pending review
    anomalies = FormSubmission.objects.filter(
        has_anomaly=True,
        workflow_status='PENDING'
    ).order_by('-date_submitted')

    context = {
        'flagged_docs': anomalies,
    }
    return render(request, 'pl_anomalies.html', context)

@login_required
def admin_locks(request):
    # Fetch all document templates so admins can lock/unlock them
    templates = DocumentTemplate.objects.all().order_by('title')

    context = {
        'templates': templates,
    }
    return render(request, 'admin_locks.html', context)


@login_required
def toggle_document_lock(request, template_id):
    """Toggles the locked status of a single document template."""
    template = get_object_or_404(DocumentTemplate, id=template_id)
    template.is_locked = not template.is_locked
    template.save()
    messages.success(request, f"Status updated for {template.title}.")
    return redirect('admin_locks')

@login_required
def bulk_toggle_locks(request, action):
    # Only allow Admins, Registry, or PLs
    if request.user.role not in ['admin', 'registry', 'pl'] and not request.user.is_superuser:
        raise PermissionDenied("You do not have permission to modify template locks.")

    # Process the bulk update
    if request.method == 'POST':
        if action == 'lock_all':
            DocumentTemplate.objects.all().update(is_locked=True)
            messages.warning(request, "🔒 All documents have been locked.")
            
        elif action == 'unlock_all':
            DocumentTemplate.objects.all().update(is_locked=False)
            messages.success(request, "🔓 All documents have been unlocked.")

    # Redirect back to the dashboard 
    return redirect('admin_locks')

@login_required
def semantic_search(request):
    query = request.GET.get('q', '')
    results = []
    ai_answer = None
    
    if query:
        # Generate the AI answer and extract the matched IDs
        ai_result = perform_semantic_search(query)
        ai_answer = ai_result.get('answer', '')
        matched_ids = ai_result.get('submission_ids', [])
        
        # Annotate full name on the fly and search across AI results and exact keywords
        results = FormSubmission.objects.annotate(
            full_name=Concat('submitter__first_name', Value(' '), 'submitter__last_name')
        ).filter(
            Q(id__in=matched_ids) |
            
            Q(id__icontains=query) | 
            
            Q(submitter__username__icontains=query) | 
            Q(submitter__first_name__icontains=query) |
            Q(submitter__last_name__icontains=query) |
            Q(full_name__icontains=query) |
            
            Q(submitter__student_profile__student_number__icontains=query) |
            Q(submitter__student_profile__ic_passport_no__icontains=query) |
            
            Q(ai_classification__icontains=query) |
            Q(ai_extracted_metadata__icontains=query)
        ).distinct() 
    else:
        results = FormSubmission.objects.all().order_by('-date_submitted')[:20]
        
    context = {
        'query': query,
        'results': results,
        'ai_answer': ai_answer,
    }
    return render(request, 'semantic_search.html', context)

@login_required
def edit_submission(request, submission_id):
    submission = get_object_or_404(FormSubmission, id=submission_id)

    # Only the original submitter can edit, and only if action is required
    if request.user != submission.submitter:
        raise PermissionDenied("You do not have permission to edit this document.")
    if submission.workflow_status != 'ACTION_REQUIRED':
        messages.error(request, "This document cannot be edited in its current state.")
        return redirect('student_dashboard')

    if request.method == 'POST':
        # Update Master Signature if they re-signed
        if request.POST.get('student_signature'):
            submission.student_signature = request.POST.get('student_signature')

        # Handle Supporting Document update (replace old file)
        if 'supporting_document' in request.FILES:
            # Delete old attachment record if it exists
            SubmissionAttachment.objects.filter(submission=submission).delete()
            SubmissionAttachment.objects.create(
                submission=submission,
                file=request.FILES['supporting_document']
            )

        # Factory gets the correct Strategy
        strategy = get_form_strategy(submission.template.title)
        
        # Process the form submission data using the specific strategy
        strategy.process_submission(request, submission)

        # Reset workflow status back to PENDING for the PL to review again
        submission.workflow_status = 'PENDING'
        submission.has_anomaly = False 
        submission.anomaly_audit_notes = ""
        submission.save()

        # Trigger AI classification using the Facade
        try:
            auto_classify_submission(submission)
        except Exception as e:
            # Handle AI failure gracefully without breaking the submission save
            print(f"AI Classification failed on update: {e}")
        
        messages.success(request, "Your corrections have been submitted for review.")
        return redirect('student_dashboard')

    all_programmes = Programme.objects.all().order_by('name')
    latest_audit = SubmissionAuditLog.objects.filter(
        submission=submission
    ).order_by('-id').first()
    
    # Use Factory to get form-specific context variables for the HTML
    strategy = get_form_strategy(submission.template.title)
    
    # Fetch the 1-to-1 data model using the strategy
    specific_data = strategy.get_specific_data(submission)
    
    form_specific_context = strategy.get_view_context(submission)
    
    context = {
        'submission': submission,
        'specific_data': specific_data, 
        'programmes': all_programmes,
        'pl_remarks': latest_audit.remarks if (latest_audit and latest_audit.remarks) else "Please review and correct your submission.",
        
        **form_specific_context 
    }
    
    return render(request, 'edit_submission.html', context)


def live_status_check(request):
    if not request.user.is_authenticated:
        return JsonResponse({'has_update': False})

    last_checked_str = request.GET.get('last_checked')
    if not last_checked_str:
        return JsonResponse({'has_update': False})

    try:
        last_checked = timezone.datetime.fromisoformat(last_checked_str.replace('Z', '+00:00'))
    except ValueError:
        last_checked = timezone.now() - timezone.timedelta(seconds=5)

    user_role = getattr(request.user, 'role', 'student')

    # STUDENT LOGIC
    if user_role == 'student':
        recent_update = FormSubmission.objects.filter(
            submitter=request.user,
            date_updated__gt=last_checked,
            workflow_status__in=['APPROVED', 'REJECTED', 'ACTION_REQUIRED']
        ).first()

        if recent_update:
            return JsonResponse({
                'has_update': True,
                'silent_reload': False,
                'doc_title': recent_update.template.title,
                'status': recent_update.get_workflow_status_display()
            })
            
    # PROGRAMME LEADER LOGIC
    elif user_role == 'pl':
        pl_prog = getattr(request.user, 'pl_profile', None)
        
        if pl_prog:
            has_new = FormSubmission.objects.filter(
                date_updated__gt=last_checked,
                submitter__student_profile__programme=pl_prog.programme
            ).exists()
        else:
            has_new = FormSubmission.objects.filter(date_updated__gt=last_checked).exists()
            
        if has_new:
            return JsonResponse({'has_update': True, 'silent_reload': True})

    # 3. ADMIN LOGIC
    elif user_role == 'admin' or request.user.is_superuser:
        has_new = FormSubmission.objects.filter(date_updated__gt=last_checked).exists()
        if has_new:
            return JsonResponse({'has_update': True, 'silent_reload': True})

    return JsonResponse({'has_update': False})