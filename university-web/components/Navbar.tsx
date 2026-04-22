"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { clearToken, getSessionUser } from "@/lib/auth";
import type { UserRead } from "@/lib/types";

const publicLinks = [
  { href: "/", label: "Ana Sayfa" },
  { href: "/vets", label: "Veterinerler" },
];

export function Navbar() {
  const [user, setUser] = useState<UserRead | null>(null);
  const router = useRouter();

  useEffect(() => {
    let active = true;

    void getSessionUser().then((sessionUser) => {
      if (active) {
        setUser(sessionUser);
      }
    });

    return () => {
      active = false;
    };
  }, []);

  const isVetUser = user?.role === "vet" || user?.role === "personel" || user?.role === "admin" || user?.role === "superadmin";

  return (
    <header className="sticky top-0 z-30 border-b border-emerald-100/80 bg-white/90 backdrop-blur">
      <nav className="mx-auto flex w-full max-w-6xl flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between md:px-6">
        <Link href="/" className="text-sm font-semibold tracking-wide text-emerald-700 md:text-base">
          UniVet Web
        </Link>

        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:justify-end md:gap-3">
          {publicLinks.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 transition hover:bg-emerald-50 hover:text-emerald-700 md:px-3 md:text-sm"
            >
              {link.label}
            </Link>
          ))}

          {user ? (
            <>
              <Link
                href="/appointments"
                className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 transition hover:bg-emerald-50 hover:text-emerald-700 md:px-3 md:text-sm"
              >
                Randevularim
              </Link>
              {isVetUser ? (
                <Link
                  href="/vet-dashboard"
                  className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 transition hover:bg-emerald-50 hover:text-emerald-700 md:px-3 md:text-sm"
                >
                  Vet Paneli
                </Link>
              ) : null}
              <button
                type="button"
                onClick={() => {
                  clearToken();
                  setUser(null);
                  router.replace("/");
                  router.refresh();
                }}
                className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 transition hover:bg-rose-50 hover:text-rose-700 md:px-3 md:text-sm"
              >
                Cikis
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 transition hover:bg-emerald-50 hover:text-emerald-700 md:px-3 md:text-sm"
              >
                Giris
              </Link>
              <Link
                href="/register"
                className="rounded-md bg-emerald-600 px-3 py-2 text-xs font-semibold text-white transition hover:bg-emerald-700 md:text-sm"
              >
                Kayit Ol
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}
