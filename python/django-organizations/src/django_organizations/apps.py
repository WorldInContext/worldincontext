from django.apps import AppConfig


class OrganizationsConfig(AppConfig):
    name = "django_organizations"
    #: Prefix of the table names, which are part of the SQL contract.
    label = "organizations"
    verbose_name = "Organizations"
    default_auto_field = "django.db.models.BigAutoField"
