"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { resetPassword } from "@/lib/auth";

export default function ResetPasswordPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto flex min-h-[70vh] w-full max-w-md items-center px-4 py-8">
        <Suspense fallback={<p className="w-full text-sm text-slate-600">Şifre sıfırlama sayfası yükleniyor...</p>}>
          <ResetPasswordContent />
        </Suspense>
      </main>
    </>
  );
}

function ResetPasswordContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    if (!success) {
      return;
    }

    const timeoutId = window.setTimeout(() => {
      router.push("/login");
    }, 2000);

    return () => {
      window.clearTimeout(timeoutId);
    };
  }, [router, success]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (!token) {
      setError("Şifre sıfırlama bağlantısı eksik veya geçersiz.");
      return;
    }

    if (password.length < 8) {
      setError("Yeni şifre en az 8 karakter olmalıdır.");
      return;
    }

    if (password !== confirmPassword) {
      setError("Şifre tekrarı yeni şifre ile eşleşmiyor.");
      return;
    }

    setIsSubmitting(true);

    try {
      await resetPassword(token, password);
      setSuccess("Şifreniz başarıyla güncellendi. Giriş sayfasına yönlendiriliyorsunuz...");
      setPassword("");
      setConfirmPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Şifre sıfırlanamadı.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <section className="w-full rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="text-2xl font-bold text-slate-900">Yeni Şifre Belirle</h1>
      <p className="mt-1 text-sm text-slate-600">
        Güvenli bir şifre belirleyin ve hesabınıza tekrar giriş yapın.
      </p>

      {!token ? (
        <div className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-800">
          Şifre sıfırlama bağlantısı eksik görünüyor. E-postanızdaki güncel bağlantıyı kullanın veya yeni bir istek oluşturun.
        </div>
      ) : null}

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        <div>
          <label htmlFor="password" className="mb-1 block text-sm font-semibold text-slate-700">
            Yeni Şifre
          </label>
          <input
            id="password"
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
            placeholder="En az 8 karakter"
            minLength={8}
            required
          />
        </div>
        <div>
          <label htmlFor="confirmPassword" className="mb-1 block text-sm font-semibold text-slate-700">
            Yeni Şifre Tekrarı
          </label>
          <input
            id="confirmPassword"
            type="password"
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
            placeholder="Yeni şifreyi tekrar yazın"
            minLength={8}
            required
          />
        </div>

        {error ? <p className="text-sm text-rose-600">{error}</p> : null}
        {success ? <p className="text-sm text-emerald-600">{success}</p> : null}

        <button
          type="submit"
          disabled={isSubmitting || !token}
          className="w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          {isSubmitting ? "Şifre Güncelleniyor..." : "Şifreyi Güncelle"}
        </button>
      </form>

      <div className="mt-4 flex flex-wrap gap-3 text-sm text-slate-600">
        <Link href="/login" className="font-semibold text-emerald-700 hover:text-emerald-800">
          Giriş sayfasına dön
        </Link>
        <Link href="/forgot-password" className="font-semibold text-emerald-700 hover:text-emerald-800">
          Yeni bağlantı iste
        </Link>
      </div>
    </section>
  );
}
