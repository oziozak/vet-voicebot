import type { Metadata } from "next";
import { VetsPageClient } from "./vets-page-client";

export const metadata: Metadata = {
  title: "Veterinerler | UniVet",
  description: "Universite veteriner klinigindeki aktif hekimleri inceleyin, uygun saati secip randevu olusturun.",
};

export default function VetsPage() {
  return <VetsPageClient />;
}
