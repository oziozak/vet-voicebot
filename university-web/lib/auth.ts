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

async function parseAuthError(response: Response, fallbackMessage: string): Promise<never> {
  const contentType = response.headers.get("content-type") ?? "";

  if (contentType.includes("application/json")) {
    const payload = (await response.json()) as {
      detail?:
        | string
        | { msg?: string }[]
        | {
            code?: string;
            reason?: string;
            message?: string;
          };
      message?:
        | string
        | {
            code?: string;
            reason?: string;
            message?: string;
          };
      errors?: { message?: string }[];
    };
    if (typeof payload.detail === "string") {
      throw new Error(payload.detail);
    }
    if (Array.isArray(payload.detail) && payload.detail[0]?.msg) {
      throw new Error(payload.detail[0].msg);
    }
    if (
      payload.detail &&
      typeof payload.detail === "object" &&
      !Array.isArray(payload.detail)
    ) {
      if (payload.detail.reason) {
        throw new Error(payload.detail.reason);
      }
      if (payload.detail.message) {
        throw new Error(payload.detail.message);
      }
    }
    if (payload.message) {
      if (typeof payload.message === "string") {
        throw new Error(payload.message);
      }
      if (payload.message.reason) {
        throw new Error(payload.message.reason);
      }
      if (payload.message.message) {
        throw new Error(payload.message.message);
      }
    }
    if (payload.errors?.[0]?.message) {
      throw new Error(payload.errors[0].message);
    }
  } else {
    const text = await response.text();
    if (text) {
      throw new Error(text);
    }
  }

  throw new Error(fallbackMessage);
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
    return parseAuthError(response, "Giriş başarısız. E-posta veya şifreyi kontrol edin.");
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
    return parseAuthError(response, "Kayıt işlemi başarısız.");
  }

  return (await response.json()) as UserRead;
}

export async function requestPasswordReset(email: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/auth/forgot-password`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email }),
  });

  if (!response.ok) {
    return parseAuthError(
      response,
      "Şifre sıfırlama isteği gönderilemedi. Lütfen daha sonra tekrar deneyin.",
    );
  }
}

export async function resetPassword(token: string, password: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/auth/reset-password`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ token, password }),
  });

  if (!response.ok) {
    return parseAuthError(response, "Şifre sıfırlanamadı. Bağlantınızı veya şifrenizi kontrol edin.");
  }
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
