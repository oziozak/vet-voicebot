from urllib.parse import quote

from settings import settings


def get_photo_url(photo_path: str | None) -> str | None:
    """
    Build public Supabase Storage URL for vet photos.

    Expected bucket: vet-photos (public)
    """
    if not photo_path:
        return None

    if photo_path.startswith(("http://", "https://")):
        return photo_path

    base_url = settings.SUPABASE_URL.rstrip("/")
    if not base_url:
        return None

    normalized_path = photo_path.strip().lstrip("/")
    if not normalized_path:
        return None

    encoded_path = "/".join(quote(segment, safe="") for segment in normalized_path.split("/"))
    return f"{base_url}/storage/v1/object/public/vet-photos/{encoded_path}"
