import Link from "next/link";

const links = [
  { href: "/", label: "Ana Sayfa" },
  { href: "/vets", label: "Veterinerler" },
  { href: "/appointments", label: "Randevularim" },
  { href: "/login", label: "Giris" },
];

export function Navbar() {
  return (
    <header className="sticky top-0 z-30 border-b border-emerald-100/80 bg-white/90 backdrop-blur">
      <nav className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-3 md:px-6">
        <Link href="/" className="text-sm font-semibold tracking-wide text-emerald-700 md:text-base">
          UniVet Web
        </Link>
        <ul className="flex items-center gap-2 md:gap-4">
          {links.map((link) => (
            <li key={link.href}>
              <Link
                href={link.href}
                className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 transition hover:bg-emerald-50 hover:text-emerald-700 md:px-3 md:text-sm"
              >
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}
