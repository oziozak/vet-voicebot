interface BookingConfirmationProps {
  vetName: string;
  dateTime: string;
  ownerName: string;
  petName?: string;
}

export function BookingConfirmation({ vetName, dateTime, ownerName, petName }: BookingConfirmationProps) {
  return (
    <section className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
      <h3 className="text-base font-semibold text-emerald-800">Randevu Olusturuldu</h3>
      <p className="mt-2 text-sm text-emerald-900">
        {ownerName} icin {petName ? `${petName} adina ` : ""}{vetName} ile {dateTime} tarihli randevu kaydedildi.
      </p>
    </section>
  );
}
