import type { Viewport } from "next";
import type { ReactNode } from "react";
import Header from "@/components/Header";
import "./globals.css";

export const metadata = {
  title: "SmartCampus AI — Orientation IIT / ISB",
  description: "Assistant d'orientation universitaire en français, tunisien et Arabizi",
};

// mobile : le clavier réduit la zone visible au lieu de passer par-dessus le champ du chat (SA-83)
export const viewport: Viewport = { width: "device-width", initialScale: 1, interactiveWidget: "resizes-content" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr">
      <body>
        <Header />
        {children}
      </body>
    </html>
  );
}
