from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin


class ProtectedUserAdmin(UserAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).filter(deletion__isnull=True)

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.unregister(get_user_model())
admin.site.register(get_user_model(), ProtectedUserAdmin)
