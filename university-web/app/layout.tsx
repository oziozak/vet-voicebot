import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "UniVet Randevu Platformu",
  description: "Universite veteriner randevu ve yonetim platformu MVP arayuzu",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="tr">
      <body className="antialiased">{children}</body>
    </html>
  );
}
