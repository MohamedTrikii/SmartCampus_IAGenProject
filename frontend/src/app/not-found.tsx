import Link from "next/link";

export const metadata = { title: "Page introuvable — SmartCampus AI" };

export default function NotFound() {
  return (
    <main className="auth-card">
      <h1>Page introuvable</h1>
      <p className="muted">Cette adresse n&apos;existe pas ou n&apos;existe plus.</p>
      <p>
        <Link href="/" className="btn">Revenir au chat</Link>
      </p>
      <p>
        <Link href="/formations">Voir les formations</Link>
      </p>
    </main>
  );
}
