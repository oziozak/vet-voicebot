"use client";

import type { JwtLoginResponse, UserCreate, UserRead } from "./types";

const TOKEN_KEY = "university_web_jwt";
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(TOKEN_KEY);
}

export async function loginJwt(email: string, password: string): Promise<JwtLoginResponse> {
  const form = new URLSearchParams();
  form.set("username", email);
  form.set("password", password);

  const res = await fetch(`${API_BASE_URL}/auth/jwt/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: form,
  });

  if (!res.ok) {
    throw new Error("Giris basarisiz. E-posta veya sifreyi kontrol edin.");
  }

  const payload = (await res.json()) as JwtLoginResponse;
  setToken(payload.access_token);
  return payload;
}

export async function registerUser(input: UserCreate): Promise<UserRead> {
  const res = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(input),
  });

  if (!res.ok) {
    const message = await res.text();
    throw new Error(message || "Kayit islemi basarisiz.");
  }

  return (await res.json()) as UserRead;
}
