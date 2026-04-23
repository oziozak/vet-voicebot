import type { Metadata } from "next";
import { VetsPageClient } from "./vets-page-client";

export const metadata: Metadata = {
  title: "Veterinerler | UniVet",
  description: "Üniversite veteriner kliniğindeki aktif hekimleri inceleyin, uygun saati seçip randevu oluşturun.",
};

export default function VetsPage() {
  return <VetsPageClient />;
}
