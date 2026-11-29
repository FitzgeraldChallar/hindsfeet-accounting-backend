
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


# Use R2 in production and local filesystem storage during development.
if getattr(settings, "USE_R2_STORAGE", False):
    from storages.backends.s3 import S3Storage

    BaseCompanyLogoStorage = S3Storage
else:
    BaseCompanyLogoStorage = FileSystemStorage


@deconstructible
class CompanyLogoStorage(BaseCompanyLogoStorage):
    """
    Storage backend dedicated to company logos.

    Production: Cloudflare R2.
    Development: Local Django media directory.
    """

    def __init__(self, *args, **kwargs):
        if getattr(settings, "USE_R2_STORAGE", False):
            kwargs.setdefault(
                "bucket_name",
                settings.R2_BUCKET_NAME,
            )
            kwargs.setdefault(
                "access_key",
                settings.R2_ACCESS_KEY_ID,
            )
            kwargs.setdefault(
                "secret_key",
                settings.R2_SECRET_ACCESS_KEY,
            )
            kwargs.setdefault(
                "endpoint_url",
                settings.R2_ENDPOINT_URL,
            )
            kwargs.setdefault(
                "region_name",
                "auto",
            )
            kwargs.setdefault(
                "custom_domain",
                settings.R2_CUSTOM_DOMAIN,
            )
            kwargs.setdefault(
                "querystring_auth",
                False,
            )
            kwargs.setdefault(
                "file_overwrite",
                False,
            )
            kwargs.setdefault(
                "default_acl",
                None,
            )
            kwargs.setdefault(
                "object_parameters",
                {
                    "CacheControl": "max-age=86400",
                },
            )

        super().__init__(*args, **kwargs)
