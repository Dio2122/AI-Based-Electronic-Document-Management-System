# documents/strategies.py

from .models import (
    DataResultAppeal, DataChangeProgramme, DataStudentLeave, GridLeaveClass,
    DataResit, GridResitSubject, DataCounselling, DataDeferment, 
    DataWithdrawal, DataAddDrop, GridAddDropSubject, DataExtenuating, 
    GridExtenuatingAssessment, Programme
)
from django.forms.models import model_to_dict

class FormStrategy:
    """
    The base contract that all concrete form strategies must follow.
    """
    def get_specific_data(self, submission):
        return None

    def get_view_context(self, submission):
        return {}

    def get_ai_evaluation_rules(self, submission, sub_date):
        return ("", [])

    def process_submission(self, request, submission):
        """Processes and saves the form-specific POST data from the edit view."""
        pass

    def get_full_dictionary(self, submission):
        """
        Pulls the complete, saved dataset from the database.
        """
        specific_data_model = self.get_specific_data(submission)
        
        if specific_data_model:
            return model_to_dict(specific_data_model, exclude=['id', 'submission'])
        return {}

# ==========================================
# CONCRETE STRATEGIES (1-to-1 Forms)
# ==========================================

class AppealStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_appeal', None)

    def get_ai_evaluation_rules(self, submission, sub_date):
        rules = [
            """
            RULE: Evaluate the "Details of Appeal" section and apply the following logic:
            1. METADATA FORMAT: "Student appealed the examination result for [Subject Code] - [Subject Title]. Details: [Brief Summary of Appeal Description]."
            2. ANOMALY TRIGGER: Scan the DIGITAL FORM INPUTS. Flag as anomaly if ANY of the following fields are blank: Subject Title, Subject Code, Date of Examination, Appeal Description.
            3. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return ("", rules)

    def process_submission(self, request, submission):
        DataResultAppeal.objects.update_or_create(
            submission=submission,
            defaults={
                'semester_term_snapshot': request.POST.get('semester_term'),
                'subject_code': request.POST.get('subject_code'),
                'subject_title': request.POST.get('subject_title'),
                'date_of_exam': request.POST.get('date_of_examination') or None,
                'appeal_description': request.POST.get('appeal_description')
            }
        )


class ChangeProgrammeStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_changeprog', None)

    def get_ai_evaluation_rules(self, submission, sub_date):
        rules = [
            """
            RULE: Evaluate the "Request for" section and apply the corresponding logic:
            
            1. METADATA FORMAT: "Student requested a [Change of Programme / Change of Intake / Summarize Others] from [Previous Detail] to [New Detail]."

            2. CRITICAL CHECKBOX RULE (ANOMALY TRIGGER): You MUST verify which reason the student selected by scanning the DIGITAL FORM INPUTS for the exact text 'YES (Selected)'. 
            - If 'Is Req Change Programme' is 'YES (Selected)', flag an anomaly if the 'Previous Programme Code' or 'New Programme Code' fields are empty or None.
            - If 'Is Req Change Intake' is 'YES (Selected)', flag an anomaly if the 'Previous Intake' or 'New Intake' fields are empty or None.
            - If 'Is Req Others' is 'YES (Selected)', flag an anomaly if the 'Req Others Specify' field is empty or None.
            - SEVERE ANOMALY: If ALL request checkboxes ('Is Req Change Programme', 'Is Req Change Intake', 'Is Req Others') are marked as 'NO', this is an invalid form. You MUST deduct at least 50 points from the confidence score and flag the anomaly: 'No request type selected.'

            3. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return ("", rules)

    def process_submission(self, request, submission):
        # --- ADDED: Fetch the student's current profile securely from the backend ---
        student_profile = getattr(request.user, 'student_profile', None)
        current_prog = student_profile.programme if student_profile else None
        
        # Existing new programme logic
        new_prog_id = request.POST.get('new_programme')
        new_prog_name = ""
        if new_prog_id:
            try:
                new_prog = Programme.objects.get(id=new_prog_id)
                new_prog_name = new_prog.name 
            except Programme.DoesNotExist:
                pass
        
        others_text = request.POST.get('req_others_specify')
        
        DataChangeProgramme.objects.update_or_create(
            submission=submission,
            defaults={
                # --- ADDED: Pulling current data directly from the profile, bypassing the HTML ---
                'previous_programme_name': current_prog.name if current_prog else '',
                'previous_programme_code': current_prog.code if current_prog else '',
                'previous_intake': student_profile.intake if (student_profile and student_profile.intake) else '',
                
                # --- YOUR EXISTING LOGIC ---
                'is_req_change_programme': request.POST.get('req_change_programme') == 'on',
                'is_reason_progression': request.POST.get('req_progression') == 'on',
                'is_reason_transfer': request.POST.get('req_transfer') == 'on',
                'is_req_change_intake': request.POST.get('req_change_intake') == 'on',
                'is_req_others': bool(others_text and others_text.strip()),
                'req_others_specify': others_text,
                'new_programme_name': new_prog_name,
                'new_programme_code': request.POST.get('new_programme_code'),
                'new_intake': request.POST.get('new_intake')
            }
        )


class CounsellingStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_counselling', None)

    def get_ai_evaluation_rules(self, submission, sub_date):
        rules = [
            """
            RULE: Evaluate the Academic Counselling Form and apply the following logic:
            1. METADATA FORMAT: "Academic counselling recorded for [Subject Code/Subject Name] due to [Selected Counselling Problem]."
            2. PROBLEM VERIFICATION: Scan the DIGITAL FORM INPUTS for the "counselling problem" section.
               - ANOMALY TRIGGER: Flag as anomaly if "Poor Attendance" is selected but the "Absent ___ days" or "Date Absent" fields are blank.
               - ANOMALY TRIGGER: Flag as anomaly if "Others" is selected but no specification is provided.
            3. ACTION VERIFICATION: Scan the DIGITAL FORM INPUTS for the "Action Taken" section.
               - ANOMALY TRIGGER: Flag as anomaly if an action is ticked (e.g., Warning Letter, E-mail, Phone Call) but the corresponding "Date" field is missing.
            4. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return ("", rules)

    def process_submission(self, request, submission):
        absent_days = request.POST.get('attendance_absent_days')
        DataCounselling.objects.update_or_create(
            submission=submission,
            defaults={
                'subject_code': request.POST.get('subject_code'),
                'subject_name': request.POST.get('subject_name'),
                'is_prob_poor_attendance': request.POST.get('is_prob_poor_attendance') == 'on',
                'is_prob_academic_performance': request.POST.get('is_prob_academic_performance') == 'on',
                'is_prob_attitude_problem': request.POST.get('is_prob_attitude_problem') == 'on',
                'is_prob_others': request.POST.get('is_prob_others') == 'on',
                'prob_others_specify': request.POST.get('prob_others_specify'),
                'attendance_absent_days': int(absent_days) if absent_days else None,
                'attendance_date_absent': request.POST.get('attendance_date_absent'),
                'assessment_coursework': request.POST.get('assessment_coursework'),
                'assessment_mid_term': request.POST.get('assessment_mid_term'),
                'is_action_warning_letter': request.POST.get('is_action_warning_letter') == 'on',
                'action_warning_letter_date': request.POST.get('action_warning_letter_date') or None,
                'is_action_email': request.POST.get('is_action_email') == 'on',
                'action_email_date': request.POST.get('action_email_date') or None,
                'is_action_phone_call': request.POST.get('is_action_phone_call') == 'on',
                'action_phone_call_date': request.POST.get('action_phone_call_date') or None,
                'is_action_personal_advice': request.POST.get('is_action_personal_advice') == 'on',
                'action_personal_advice_date': request.POST.get('action_personal_advice_date') or None,
                'is_action_others': request.POST.get('is_action_others') == 'on',
                'action_others_specify': request.POST.get('action_others_specify'),
                'student_remarks': request.POST.get('student_remarks')
            }
        )


class DefermentStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_deferment', None)

    def get_ai_evaluation_rules(self, submission, sub_date):
        rules = [
            """
            RULE: Evaluate the Request for Deferment of Studies form and apply the following logic:
            1. METADATA FORMAT: "Student requested a study deferment from [Start Date] to [Return Date] due to [Summarized Reason for Deferment]."
            2. FIELD VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: Flag as anomaly if "Reason for Deferment", "Start Date", or "Return Date" are left blank.
            3. SUPPORTING DOCUMENT VERIFICATION: Scan the RAW OCR TEXT for corroborating evidence. 
               - ANOMALY TRIGGER: Flag as anomaly if there is no text indicating additional supporting documentation was attached.
            4. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return ("", rules)

    def process_submission(self, request, submission):
        DataDeferment.objects.update_or_create(
            submission=submission,
            defaults={
                'reason_for_deferment': request.POST.get('deferment_reason'),
                'start_date': request.POST.get('deferment_start') or None,
                'return_date': request.POST.get('return_date') or None
            }
        )


class WithdrawalStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_withdrawal', None)

    def get_ai_evaluation_rules(self, submission, sub_date):
        rules = [
            """
            RULE: Evaluate the Request to Withdraw from Programme form and apply the following logic:
            1. METADATA FORMAT: "Student requested withdrawal due to [List Checked Categories]. Details: [Brief Summary of Written Explanation]."
            2. TRANSFER VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: IF "Transfer to Partner Institution" OR "Leave for Other Institution" is checked, flag as anomaly if the corresponding "Name of Institution" or "Name of Programme" fields are blank.
            3. EXPLANATION VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: Flag as anomaly if no reason category is checked at all.
               - ANOMALY TRIGGER: Flag as anomaly if the detailed reasons/explanation box is completely blank.
            4. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return ("", rules)

    def process_submission(self, request, submission):
        DataWithdrawal.objects.update_or_create(
            submission=submission,
            defaults={
                'is_transfer_partner': request.POST.get('transfer_partner_cb') == 'on',
                'is_leave_other': request.POST.get('leave_other_cb') == 'on',
                'is_reason_pers_family': request.POST.get('pr_family') == 'on',
                'is_reason_pers_financial': request.POST.get('pr_financial') == 'on',
                'is_reason_pers_health': request.POST.get('pr_health') == 'on',
                'is_reason_pers_work': request.POST.get('pr_work') == 'on',
                'is_reason_pers_home_country': request.POST.get('pr_return_home') == 'on',
                'is_reason_pers_others': request.POST.get('pr_others') == 'on',
                'is_reason_prog_cannot_cope': request.POST.get('prog_not_cope') == 'on',
                'is_reason_prog_no_interest': request.POST.get('prog_no_interest') == 'on',
                'is_reason_prog_others': request.POST.get('prog_others') == 'on',
                'is_reason_qual_programme': request.POST.get('qual_programme') == 'on',
                'is_reason_qual_staff': request.POST.get('qual_staff') == 'on',
                'is_reason_qual_service': request.POST.get('qual_service') == 'on',
                'is_reason_qual_environment': request.POST.get('qual_environment') == 'on',
                'is_reason_qual_others': request.POST.get('qual_others') == 'on',
                'transfer_partner_inst_name': request.POST.get('partner_institution_name'),
                'transfer_partner_prog_name': request.POST.get('partner_programme_name'),
                'leave_other_inst_name': request.POST.get('other_institution_name'),
                'leave_other_prog_name': request.POST.get('other_programme_name'),
                'detailed_reasons_text': request.POST.get('withdrawal_details')
            }
        )


# ==========================================
# CONCRETE STRATEGIES (1-to-Many Grid Forms)
# ==========================================

class LeaveFormStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_studentleave', None)

    def get_view_context(self, submission):
        return {'leave_classes': submission.leave_classes.all()}

    def get_ai_evaluation_rules(self, submission, sub_date):
        leave_classes = submission.leave_classes.all()
        requested_dates = [cls.class_date.strftime('%Y-%m-%d') if hasattr(cls.class_date, 'strftime') else str(cls.class_date) for cls in leave_classes if cls.class_date]
        dates_str = ", ".join(requested_dates) if requested_dates else "None specified"

        extra_inputs = "\n--- CLASSES MISSED TABLE ---\n"
        if leave_classes.exists():
            for c in leave_classes:
                extra_inputs += f"- Subject: {c.subject_info}, Lecturer: {c.lecturer_name}, Date: {c.class_date}\n"
        else:
            extra_inputs += "[EMPTY - NO CLASSES LISTED]\n"

        rules = [
            f"""
            RULE: Evaluate the Leave Application based on these strict constraints:
            1. METADATA FORMAT: "Student requested leave on {dates_str} due to [Brief Reason]."
            2. TIME CONSTRAINT (3 DAYS): The application date is {sub_date}. The requested class absence dates are {dates_str}. You MUST flag an anomaly if the application was submitted less than 3 days before the earliest absence date.
            3. TABLE VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: Flag as anomaly if NO classes are listed in the CLASSES MISSED TABLE (the grid is empty).
            4. SUPPORTING DOCUMENT VERIFICATION: Scan the RAW OCR TEXT for corroborating evidence of the leave. 
               - ANOMALY TRIGGER: Flag as anomaly if the OCR text contains NO evidence supporting the leave request, or if dates do not align.
            5. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return (extra_inputs, rules)

    def process_submission(self, request, submission):
        DataStudentLeave.objects.update_or_create(
            submission=submission,
            defaults={'reason_for_leave': request.POST.get('leave_reason')}
        )
        
        GridLeaveClass.objects.filter(submission=submission).delete()
        for i in range(1, 7):
            subject = request.POST.get(f'class_subject_{i}')
            if subject: 
                GridLeaveClass.objects.create(
                    submission=submission,
                    subject_info=subject,
                    lecturer_name=request.POST.get(f'class_lecturer_{i}'),
                    class_date=request.POST.get(f'class_date_{i}') or None
                )

    def get_view_context(self, submission):
        if not submission:
            return {'leave_classes': []}
        return {'leave_classes': submission.leave_classes.all()}


class ResitStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_resit', None)

    def get_view_context(self, submission):
        return {'resit_subjects': submission.resit_subjects.all()}

    def get_ai_evaluation_rules(self, submission, sub_date):
        resit_subjects = submission.resit_subjects.all()
        subjects_str = ", ".join([f"{s.subject_code}" for s in resit_subjects]) if resit_subjects.exists() else "Unspecified subjects"

        extra_inputs = "\n--- RESIT SUBJECTS TABLE ---\n"
        if resit_subjects.exists():
            for s in resit_subjects:
                extra_inputs += f"- Subject Code: {s.subject_code}, Subject Title: {s.subject_title}\n"
        else:
            extra_inputs += "[EMPTY - NO SUBJECTS LISTED]\n"

        rules = [
            f"""
            RULE: Evaluate the Resit Examination Application and apply the following logic:
            1. METADATA FORMAT: "Student applied to resit the following subject codes: {subjects_str}."
            2. TABLE VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: Flag as anomaly if NO resit subjects are listed (the table is completely empty).
               - ANOMALY TRIGGER: For any listed subject, flag as anomaly if the "Subject Code" or "Subject Title" fields are blank.
            3. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return (extra_inputs, rules)

    def process_submission(self, request, submission):
        DataResit.objects.update_or_create(
            submission=submission,
            defaults={'semester_term_snapshot': request.POST.get('semester_term')}
        )
        
        GridResitSubject.objects.filter(submission=submission).delete()
        for i in range(1, 5):
            code = request.POST.get(f'subject_code_{i}')
            title = request.POST.get(f'subject_title_{i}')
            if code or title: 
                GridResitSubject.objects.create(
                    submission=submission,
                    subject_code=code,
                    subject_title=title
                )

    def get_view_context(self, submission):
        if not submission:
            return {'resit_subjects': []}
        return {'resit_subjects': submission.resit_subjects.all()}


class AddDropStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_adddrop', None)

    def get_view_context(self, submission):
        return {
            'adds': submission.adddrop_subjects.filter(action__iexact='ADD'),
            'drops': submission.adddrop_subjects.filter(action__iexact='DROP')
        }

    def get_ai_evaluation_rules(self, submission, sub_date):
        adddrop_subjects = submission.adddrop_subjects.all()
        extra_inputs = "\n--- ADD/DROP SUBJECTS TABLE ---\n"
        added_codes = []
        dropped_codes = []
        
        if adddrop_subjects.exists():
            for s in adddrop_subjects:
                extra_inputs += f"- Action: {s.action}, Code: {s.subject_code}, Description: {s.subject_description}\n"
                if s.action and s.action.upper() == 'ADD':
                    added_codes.append(s.subject_code)
                elif s.action and s.action.upper() == 'DROP':
                    dropped_codes.append(s.subject_code)
        else:
            extra_inputs += "[EMPTY - NO SUBJECTS LISTED]\n"
            
        add_str = f"Add: {', '.join(added_codes)}" if added_codes else "Add: None"
        drop_str = f"Drop: {', '.join(dropped_codes)}" if dropped_codes else "Drop: None"

        rules = [
            f"""
            RULE: Evaluate the Requisition to Add / Drop Subject / Credit Note form and apply the following logic:
            1. METADATA FORMAT: "Student requested to [{add_str} / {drop_str}]." 
            2. SUBJECT TABLE VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: Flag as anomaly if NO subjects are being added or dropped (both grids empty).
               - ANOMALY TRIGGER: For any filled row, flag if the "Subject Code" or "Subject Description" is blank.
            3. JUSTIFICATION VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: IF subjects are listed to be dropped, flag as anomaly if the "Justification to drop subject" box is empty.
            4. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return (extra_inputs, rules)


    def process_submission(self, request, submission):
        DataAddDrop.objects.update_or_create(
            submission=submission,
            defaults={
                'semester_snapshot': request.POST.get('current_semester'),
                'justification_to_drop': request.POST.get('add_drop_justification')
            }
        )

        active_grid_ids = []
        for i in range(1, 7):
            drop_id = request.POST.get(f'drop_id_{i}')
            drop_code = request.POST.get(f'drop_code_{i}')
            drop_desc = request.POST.get(f'drop_desc_{i}')
            if drop_code:
                if drop_id:
                    GridAddDropSubject.objects.filter(id=drop_id, submission=submission).update(subject_code=drop_code, subject_description=drop_desc)
                    active_grid_ids.append(drop_id)
                else:
                    new_drop = GridAddDropSubject.objects.create(submission=submission, action='DROP', subject_code=drop_code, subject_description=drop_desc)
                    active_grid_ids.append(new_drop.id)

            add_id = request.POST.get(f'add_id_{i}')
            add_code = request.POST.get(f'add_code_{i}')
            add_desc = request.POST.get(f'add_desc_{i}')
            if add_code:
                if add_id:
                    GridAddDropSubject.objects.filter(id=add_id, submission=submission).update(subject_code=add_code, subject_description=add_desc)
                    active_grid_ids.append(add_id)
                else:
                    new_add = GridAddDropSubject.objects.create(submission=submission, action='ADD', subject_code=add_code, subject_description=add_desc)
                    active_grid_ids.append(new_add.id)

        GridAddDropSubject.objects.filter(submission=submission).exclude(id__in=active_grid_ids).delete()

    def get_view_context(self, submission):
        if not submission:
            return {'adds': [], 'drops': []}
        return {
            'adds': submission.adddrop_subjects.filter(action__iexact='ADD'),
            'drops': submission.adddrop_subjects.filter(action__iexact='DROP')
        }


class ExtenuatingStrategy(FormStrategy):
    def get_specific_data(self, submission):
        return getattr(submission, 'data_extenuating', None)

    def get_view_context(self, submission):
        return {'extenuating_assessments': submission.extenuating_assessments.all()}

    def get_ai_evaluation_rules(self, submission, sub_date):
        assessments = submission.extenuating_assessments.all()
        extra_inputs = "\n--- ASSESSMENTS AFFECTED TABLE ---\n"
        
        if assessments.exists():
            for a in assessments:
                extra_inputs += f"- Course: {a.course_code} {a.course_name}, Final Exam: {a.final_exam_date} (Attendance: {a.final_exam_attendance}), Continual: {a.continual_type} {a.continual_date} (Status: {a.continual_status})\n"
        else:
            extra_inputs += "[EMPTY - NO ASSESSMENTS LISTED]\n"

        rules = [
            """
            RULE: Evaluate the Student Extenuating Circumstances Form and apply the following logic.
            1. METADATA FORMAT: "Student filed for extenuating circumstances under [Medical / Non-Medical] grounds. Reason: [Brief Summary of Circumstances]."
            2. GROUNDS VERIFICATION: Scan the DIGITAL FORM INPUTS.
               - ANOMALY TRIGGER: Flag as anomaly if neither "Medical Ground" nor "Non-Medical Ground" is checked.
               - ANOMALY TRIGGER: Flag as anomaly if the detailed explanation box (Circumstances Affecting Assessment) is empty.
               - ANOMALY TRIGGER: Flag as anomaly if NO assessments are listed in the ASSESSMENTS AFFECTED TABLE.
            3. EVIDENCE VERIFICATION (RAW OCR): Scan the RAW OCR TEXT for attached evidence.
               - ANOMALY TRIGGER (MEDICAL): IF "Medical Ground" is checked, flag as anomaly if no external medical document text is found in the OCR.
               - ANOMALY TRIGGER (NON-MEDICAL): IF "Non-Medical Ground" is checked, flag as anomaly if the "Supportive Evidence" input is blank OR if no corroborating text is found in the OCR.
            4. GENERAL ANOMALY TRIGGER: Flag as anomaly if the Digital Signature Status is MISSING.
            """
        ]
        return (extra_inputs, rules)

    def process_submission(self, request, submission):
        DataExtenuating.objects.update_or_create(
            submission=submission,
            defaults={
                'is_non_medical_ground': request.POST.get('non_medical_ground') == 'on',
                'is_medical_ground': request.POST.get('medical_ground') == 'on',
                'circumstances_description': request.POST.get('circumstances_details'),
                'supportive_evidence': request.POST.get('supportive_evidence')
            }
        )
        
        GridExtenuatingAssessment.objects.filter(submission=submission).delete()
        for i in range(1, 7):
            code = request.POST.get(f'ext_code_{i}')
            if code:
                GridExtenuatingAssessment.objects.create(
                    submission=submission,
                    course_code=code,
                    course_name=request.POST.get(f'ext_name_{i}'),
                    final_exam_date=request.POST.get(f'ext_final_date_{i}') or None,
                    final_exam_attendance=request.POST.get(f'ext_final_status_{i}'),
                    continual_type=request.POST.get(f'ext_cont_type_{i}'),
                    continual_date=request.POST.get(f'ext_cont_date_{i}') or None,
                    continual_status=request.POST.get(f'ext_cont_status_{i}')
                )

    def get_view_context(self, submission):
        if not submission:
            return {'extenuating_assessments': []}
        return {'extenuating_assessments': submission.extenuating_assessments.all()}


class DefaultStrategy(FormStrategy):
    """Fallback strategy if a new form template is created without specific rules."""
    def get_ai_evaluation_rules(self, submission, sub_date):
        return ("", ["RULE: Standard generic processing. Ensure all fields are filled and signature is PRESENT."])


# ==========================================
# DESIGN PATTERN: FACTORY METHOD
# ==========================================
def get_form_strategy(template_title) -> FormStrategy:
    """
    Instantiates and returns the concrete Strategy behaviour 
    based on the specific form template name at runtime.
    """
    if not template_title:
        return DefaultStrategy()
        
    title = template_title.lower()
    
    if 'appeal' in title:
        return AppealStrategy()
    elif 'change' in title:
        return ChangeProgrammeStrategy()
    elif 'counselling' in title:
        return CounsellingStrategy()
    elif 'deferment' in title:
        return DefermentStrategy()
    elif 'withdraw' in title:
        return WithdrawalStrategy()
    elif 'leave' in title:
        return LeaveFormStrategy()
    elif 'resit' in title:
        return ResitStrategy()
    elif 'add/drop' in title or 'credit note' in title:
        return AddDropStrategy()
    elif 'extenuating' in title:
        return ExtenuatingStrategy()
        
    return DefaultStrategy()