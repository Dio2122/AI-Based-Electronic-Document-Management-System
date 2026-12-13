from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

# Import all your models here
from .models import (
    CustomUser, School, StaffProfile, Programme, StudentProfile,
    DocumentTemplate, FormSubmission, SubmissionAttachment, SubmissionAuditLog,
    DataAddDrop, DataChangeProgramme, DataCounselling, DataDeferment,
    DataExtenuating, DataResit, DataResultAppeal, DataStudentLeave, DataWithdrawal,
    GridAddDropSubject, GridExtenuatingAssessment, GridResitSubject, GridLeaveClass
)

# Custom User Registration
class CustomUserAdmin(UserAdmin):
    model = CustomUser
    fieldsets = UserAdmin.fieldsets + (
        ('Role Management', {'fields': ('role',)}),
    )

admin.site.register(CustomUser, CustomUserAdmin)

# Register all other tables using a loop to save space
models_to_register = [
    School, StaffProfile, Programme, StudentProfile,
    DocumentTemplate, FormSubmission, SubmissionAttachment, SubmissionAuditLog,
    DataAddDrop, DataChangeProgramme, DataCounselling, DataDeferment,
    DataExtenuating, DataResit, DataResultAppeal, DataStudentLeave, DataWithdrawal,
    GridAddDropSubject, GridExtenuatingAssessment, GridResitSubject, GridLeaveClass
]

for model in models_to_register:
    admin.site.register(model)