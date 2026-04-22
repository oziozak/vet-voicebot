"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const vetTabs = [
  { href: "/vet-dashboard", label: "Genel Bakis" },
  { href: "/vet-dashboard/appointments", label: "Randevular" },
  { href: "/vet-dashboard/slots", label: "Slot Yonetimi" },
];

export function VetDashboardTabs() {
  const pathname = usePathname();

  return (
    <div className="mt-5 flex flex-wrap gap-2">
      {vetTabs.map((tab) => {
        const isActive = pathname === tab.href;
        return (
          <Link
            key={tab.href}
            href={tab.href}
            className={`rounded-full border px-4 py-2 text-sm font-semibold transition ${
              isActive
                ? "border-emerald-600 bg-emerald-600 text-white"
                : "border-emerald-200 bg-white text-emerald-700 hover:border-emerald-300 hover:bg-emerald-50"
            }`}
          >
            {tab.label}
          </Link>
        );
      })}
    </div>
  );
}
