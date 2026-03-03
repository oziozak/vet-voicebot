"use client";

import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let supabaseClient: SupabaseClient | null = null;

function getClient(): SupabaseClient {
  if (supabaseClient) {
    return supabaseClient;
  }

  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

  if (!url || !anonKey) {
    throw new Error("Supabase env degiskenleri eksik.");
  }

  supabaseClient = createClient(url, anonKey);
  return supabaseClient;
}

function sanitizeFilename(name: string): string {
  return name.replace(/[^a-zA-Z0-9._-]/g, "-");
}

export async function uploadVetPhoto(file: File, vetId: string): Promise<string> {
  const extension = file.name.split(".").pop() ?? "jpg";
  const path = `${vetId}/${Date.now()}-${sanitizeFilename(file.name || `photo.${extension}`)}`;
  const client = getClient();

  const { error } = await client.storage.from("vet-photos").upload(path, file, {
    cacheControl: "3600",
    upsert: false,
  });

  if (error) {
    throw new Error(error.message);
  }

  return path;
}
