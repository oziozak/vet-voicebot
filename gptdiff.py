#!/usr/bin/env python3
import sys, difflib, os, argparse
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

def main():
    p = argparse.ArgumentParser(description="Safely apply GPT edits with a diff.")
    p.add_argument("file")
    p.add_argument("instructions", nargs="+")
    p.add_argument("--model", default="gpt-5-mini")  # switch to gpt-5 when needed
    args = p.parse_args()

    filename = args.file
    instructions = " ".join(args.instructions)

    with open(filename, "r", encoding="utf-8") as f:
        original = f.read()

    prompt = f"""You are a senior engineer. Modify this file per the instructions.
Return ONLY the full updated file content (no backticks, no commentary).

Instructions:
{instructions}

Current file content:
{original}
"""

    resp = client.chat.completions.create(
        model=args.model,
        messages=[{"role":"user","content":prompt}],
    )
    updated = resp.choices[0].message.content

    diff = difflib.unified_diff(
        original.splitlines(), updated.splitlines(),
        fromfile="original", tofile="updated", lineterm=""
    )
    print("\n".join(diff))

    apply = input("Apply changes? (y/n): ").strip().lower()
    if apply == "y":
        with open(filename, "w", encoding="utf-8") as f:
            f.write(updated)
        print(f"✅ Applied to {filename}")
    else:
        print("❎ Discarded.")

if __name__ == "__main__":
    main()
