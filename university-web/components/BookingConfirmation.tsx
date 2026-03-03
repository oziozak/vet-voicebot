interface BookingConfirmationProps {
  vetName: string;
  date: string;
  time: string;
  ownerName: string;
  petName: string;
}

export function BookingConfirmation({ vetName, date, time, ownerName, petName }: BookingConfirmationProps) {
  return (
    <section className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
      <h3 className="text-base font-semibold text-emerald-800">Randevu Talebi Hazir</h3>
      <p className="mt-2 text-sm text-emerald-900">
        {ownerName} icin {petName} adina {date} tarihinde saat {time} icin {vetName} ile randevu planlandi.
      </p>
      <p className="mt-1 text-xs text-emerald-700">MVP asamasinda bu ekran mock olarak calismaktadir.</p>
    </section>
  );
}
