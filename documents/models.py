from django.db import models
from django.conf import settings
from django.contrib.auth.models import AbstractUser # ADD THIS IMPORT

# ==========================================
# CUSTOM AUTHENTICATION
# ==========================================
class CustomUser(AbstractUser):
    ROLE_CHOICES = [
        ('student', 'Student'),
        ('pl', 'Programme Leader'),
        ('admin', 'Admin/Registry'),
    ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='student')

    # --- THIS FIXES THE E304 CLASH ERROR ---
    groups = models.ManyToManyField(
        'auth.Group',
        related_name='documents_customuser_set',
        blank=True,
    )
    user_permissions = models.ManyToManyField(
        'auth.Permission',
        related_name='documents_customuser_permissions',
        blank=True,
    )

    def __str__(self):
        return self.username
    
# ==========================================
# CORE IDENTITY & ACADEMIC STRUCTURE
# ==========================================

class School(models.Model):
    name = models.CharField(max_length=150, unique=True)

    def __str__(self):
        return self.name

class StaffProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        primary_key=True, 
        related_name='staff_profile'
    )
    school = models.ForeignKey(School, on_delete=models.SET_NULL, null=True, blank=True)

    def __str__(self):
        return f"{self.user.get_full_name()}"

class Programme(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=20)
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='programmes')
    leader = models.ForeignKey(StaffProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='managed_programmes')

    def __str__(self):
        return f"{self.code} - {self.name}"

class StudentProfile(models.Model):
    CAMPUS_CHOICES = [
        ("UTROPOLIS_GLENMARIE", "Utropolis Glenmarie"),
        ("BATU_KAWAN", "Batu Kawan"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="student_profile",
    )
    student_number = models.CharField(max_length=20, unique=True)
    ic_passport_no = models.CharField(max_length=50, unique=True)
    contact_number = models.CharField(max_length=20)
    programme = models.ForeignKey(
        Programme, on_delete=models.SET_NULL, null=True, blank=True
    )
    campus = models.CharField(
        max_length=50,
        choices=CAMPUS_CHOICES,
        default="UTROPOLIS_GLENMARIE",
        blank=True,
        null=True,
    )
    correspondence_address = models.TextField()
    intake = models.CharField(
        max_length=50, blank=True, null=True, help_text="e.g., Jan 2026"
    )

    def __str__(self):
        return f"{self.student_number}"

# ==========================================
# WORKFLOW ENGINE
# ==========================================

class DocumentTemplate(models.Model):
    title = models.CharField(max_length=200, unique=True)
    is_locked = models.BooleanField(default=False)

    def __str__(self):
        return self.title

class FormSubmission(models.Model):
    submitter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='submissions')
    template = models.ForeignKey(DocumentTemplate, on_delete=models.PROTECT)
    date_submitted = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    student_signature = models.TextField(blank=True, null=True, help_text="Base64 encoded PNG of the signature")
    
    STATUS_CHOICES = [
        ('PENDING', 'Pending PL Endorsement'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('ACTION_REQUIRED', 'Action Required by Student'),
    ]
    workflow_status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='PENDING')
    ai_classification = models.CharField(max_length=255, blank=True, null=True)
    ai_extracted_metadata = models.TextField(blank=True, null=True)
    ai_confidence_score = models.CharField(max_length=50, blank=True, null=True)
    has_anomaly = models.BooleanField(default=False)
    anomaly_audit_notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"SUB-{self.date_submitted.year}-{self.id:04d}"

class SubmissionAttachment(models.Model):
    submission = models.ForeignKey(FormSubmission, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='submissions/attachments/')
    uploaded_at = models.DateTimeField(auto_now_add=True)

class SubmissionAuditLog(models.Model):
    submission = models.ForeignKey(FormSubmission, on_delete=models.CASCADE, related_name='audit_logs')
    action_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action_taken = models.CharField(max_length=100)
    remarks = models.TextField(blank=True, null=True)
    action_date = models.DateTimeField(auto_now_add=True)
    signature_data = models.TextField(blank=True, null=True)

# ==========================================
# FORM-SPECIFIC HEADERS (1-TO-1 EXTENSIONS)
# ==========================================

class DataAddDrop(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_adddrop')
    semester_snapshot = models.CharField(max_length=50)
    justification_to_drop = models.TextField(blank=True, null=True)

class DataChangeProgramme(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_changeprog')
    is_req_change_programme = models.BooleanField(default=False)
    is_reason_progression = models.BooleanField(default=False)
    is_reason_transfer = models.BooleanField(default=False)
    is_req_change_intake = models.BooleanField(default=False)
    is_req_others = models.BooleanField(default=False)
    req_others_specify = models.CharField(max_length=200, blank=True, null=True)
    previous_programme_name = models.CharField(max_length=150, blank=True, null=True)
    previous_programme_code = models.CharField(max_length=50, blank=True, null=True)
    previous_intake = models.CharField(max_length=50, blank=True, null=True)
    new_programme_name = models.CharField(max_length=150, blank=True, null=True)
    new_programme_code = models.CharField(max_length=50, blank=True, null=True)
    new_intake = models.CharField(max_length=50, blank=True, null=True)

class DataCounselling(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_counselling')
    subject_code = models.CharField(max_length=50)
    subject_name = models.CharField(max_length=150)
    is_prob_poor_attendance = models.BooleanField(default=False)
    is_prob_academic_performance = models.BooleanField(default=False)
    is_prob_attitude_problem = models.BooleanField(default=False)
    is_prob_others = models.BooleanField(default=False)
    prob_others_specify = models.CharField(max_length=200, blank=True, null=True)
    attendance_absent_days = models.IntegerField(blank=True, null=True)
    attendance_date_absent = models.CharField(max_length=100, blank=True, null=True)
    assessment_coursework = models.CharField(max_length=50, blank=True, null=True)
    assessment_mid_term = models.CharField(max_length=50, blank=True, null=True)
    is_action_warning_letter = models.BooleanField(default=False)
    action_warning_letter_date = models.CharField(max_length=50, blank=True, null=True)
    is_action_email = models.BooleanField(default=False)
    action_email_date = models.CharField(max_length=50, blank=True, null=True)
    is_action_phone_call = models.BooleanField(default=False)
    action_phone_call_date = models.CharField(max_length=50, blank=True, null=True)
    is_action_personal_advice = models.BooleanField(default=False)
    action_personal_advice_date = models.CharField(max_length=50, blank=True, null=True)
    is_action_others = models.BooleanField(default=False)
    action_others_specify = models.CharField(max_length=200, blank=True, null=True)
    student_remarks = models.TextField(blank=True, null=True)

class DataDeferment(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_deferment')
    reason_for_deferment = models.TextField()
    start_date = models.DateField()
    return_date = models.DateField()

class DataExtenuating(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_extenuating')
    is_non_medical_ground = models.BooleanField(default=False)
    is_medical_ground = models.BooleanField(default=False)
    circumstances_description = models.TextField(blank=True, null=True)
    supportive_evidence = models.TextField(blank=True, null=True)

class DataResit(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_resit')
    semester_term_snapshot = models.CharField(max_length=50)

class DataResultAppeal(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_resultappeal')
    semester_term_snapshot = models.CharField(max_length=50)
    subject_code = models.CharField(max_length=50)
    subject_title = models.CharField(max_length=150)
    date_of_exam = models.DateField()
    appeal_description = models.TextField()

class DataStudentLeave(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_studentleave')
    reason_for_leave = models.TextField()

class DataWithdrawal(models.Model):
    submission = models.OneToOneField(FormSubmission, on_delete=models.CASCADE, related_name='data_withdrawal')
    is_transfer_partner = models.BooleanField(default=False)
    transfer_partner_inst_name = models.CharField(max_length=150, blank=True, null=True)
    transfer_partner_prog_name = models.CharField(max_length=150, blank=True, null=True)
    is_leave_other = models.BooleanField(default=False)
    leave_other_inst_name = models.CharField(max_length=150, blank=True, null=True)
    leave_other_prog_name = models.CharField(max_length=150, blank=True, null=True)
    is_reason_pers_family = models.BooleanField(default=False)
    is_reason_pers_financial = models.BooleanField(default=False)
    is_reason_pers_health = models.BooleanField(default=False)
    is_reason_pers_work = models.BooleanField(default=False)
    is_reason_pers_home_country = models.BooleanField(default=False)
    is_reason_pers_others = models.BooleanField(default=False)
    is_reason_prog_cannot_cope = models.BooleanField(default=False)
    is_reason_prog_no_interest = models.BooleanField(default=False)
    is_reason_prog_others = models.BooleanField(default=False)
    is_reason_qual_programme = models.BooleanField(default=False)
    is_reason_qual_staff = models.BooleanField(default=False)
    is_reason_qual_service = models.BooleanField(default=False)
    is_reason_qual_environment = models.BooleanField(default=False)
    is_reason_qual_others = models.BooleanField(default=False)
    detailed_reasons_text = models.TextField(blank=True, null=True)

# ==========================================
# GRIDS (1-TO-MANY EXTENSIONS)
# ==========================================

class GridAddDropSubject(models.Model):
    submission = models.ForeignKey(FormSubmission, on_delete=models.CASCADE, related_name='adddrop_subjects')
    action = models.CharField(max_length=10) # 'ADD' or 'DROP'
    subject_code = models.CharField(max_length=50)
    subject_description = models.CharField(max_length=150)

class GridExtenuatingAssessment(models.Model):
    submission = models.ForeignKey(FormSubmission, on_delete=models.CASCADE, related_name='extenuating_assessments')
    course_code = models.CharField(max_length=50)
    course_name = models.CharField(max_length=150)
    final_exam_date = models.CharField(max_length=50, blank=True, null=True)
    final_exam_attendance = models.CharField(max_length=20, blank=True, null=True)
    continual_type = models.CharField(max_length=100, blank=True, null=True)
    continual_date = models.CharField(max_length=50, blank=True, null=True)
    continual_status = models.CharField(max_length=50, blank=True, null=True)

class GridResitSubject(models.Model):
    submission = models.ForeignKey(FormSubmission, on_delete=models.CASCADE, related_name='resit_subjects')
    subject_code = models.CharField(max_length=50)
    subject_title = models.CharField(max_length=150)

class GridLeaveClass(models.Model):
    submission = models.ForeignKey(FormSubmission, on_delete=models.CASCADE, related_name='leave_classes')
    subject_info = models.CharField(max_length=200)
    lecturer_name = models.CharField(max_length=150)
    class_date = models.CharField(max_length=50)