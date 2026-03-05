def booking_confirmation_sms(*, vet_name: str) -> str:
    return f"Randevunuz onaylandi. Veteriner: {vet_name}."


def vet_cancellation_with_rebooking_sms(*, rebooking_url: str) -> str:
    return (
        "Randevunuz veteriner tarafindan iptal edildi. "
        f"Yeni randevu almak icin link: {rebooking_url}"
    )


def patient_cancellation_to_vet_sms() -> str:
    return "Bilgi: Hasta randevusunu iptal etti."
