from django.contrib.auth.backends import ModelBackend


class ActiveUserBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and not hasattr(user, "deletion")
