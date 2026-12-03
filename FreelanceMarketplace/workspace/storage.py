from django.conf import settings
from django.core.files.storage import FileSystemStorage

# Files live outside MEDIA/STATIC and have no public URL; see views.delivery_download.
private_storage = FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)