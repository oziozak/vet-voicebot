import type { Metadata } from "next";
import type { VetDetailResponse } from "@/lib/types";
import { VetDetailPageClient } from "./vet-detail-page-client";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const CLINIC_SLUG = process.env.NEXT_PUBLIC_CLINIC_SLUG ?? "default";

async function fetchVetMeta(vetId: string): Promise<VetDetailResponse | null> {
  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/${CLINIC_SLUG}/university/vets/${vetId}`, {
      next: { revalidate: 300 },
    });
    if (!response.ok) {
      return null;
    }
    return (await response.json()) as VetDetailResponse;
  } catch {
    return null;
  }
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const { id } = await params;
  const vet = await fetchVetMeta(id);

  if (!vet) {
    return {
      title: "Veteriner Detayi | UniVet",
      description: "Veteriner profili ve musaitlik bilgileri.",
    };
  }

  return {
    title: `${vet.full_name} | UniVet`,
    description: `${vet.full_name} veteriner profili, uzmanlik bilgisi ve uygun randevu saatleri.`,
  };
}

export default function VetDetailPage({ params }: { params: Promise<{ id: string }> }) {
  return <VetDetailPageClient params={params} />;
}
