"use client";

import { getCurrentUser } from "./api";
import type { JwtLoginResponse, RegisterUserCreate, UserRead } from "./types";

const TOKEN_KEY = "university_web_jwt";
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export function getToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  if (typeof window === "undefined") {
    return;
  }
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  if (typeof window === "undefined") {
    return;
  }
  localStorage.removeItem(TOKEN_KEY);
}

export function isAuthenticated(): boolean {
  return Boolean(getToken());
}

export async function loginJwt(email: string, password: string): Promise<JwtLoginResponse> {
  const form = new URLSearchParams();
  form.set("username", email);
  form.set("password", password);

  const response = await fetch(`${API_BASE_URL}/auth/bearer/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: form,
  });

  if (!response.ok) {
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      const payload = (await response.json()) as { detail?: string | { msg?: string }[] };
      if (typeof payload.detail === "string") {
        throw new Error(payload.detail);
      }
      if (Array.isArray(payload.detail) && payload.detail[0]?.msg) {
        throw new Error(payload.detail[0].msg);
      }
    }
    throw new Error("Giris basarisiz. E-posta veya sifreyi kontrol edin.");
  }

  const payload = (await response.json()) as JwtLoginResponse;
  setToken(payload.access_token);
  return payload;
}

export async function registerUser(input: RegisterUserCreate): Promise<UserRead> {
  const response = await fetch(`${API_BASE_URL}/auth/register`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(input),
  });

  if (!response.ok) {
    const message = await response.text();
    throw new Error(message || "Kayit islemi basarisiz.");
  }

  return (await response.json()) as UserRead;
}

export async function getSessionUser(): Promise<UserRead | null> {
  if (!getToken()) {
    return null;
  }

  try {
    return await getCurrentUser();
  } catch {
    clearToken();
    return null;
  }
}
