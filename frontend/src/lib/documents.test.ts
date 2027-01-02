import { describe, expect, it } from "vitest";
import {
  chatAvailability, docTypeLabel, documentsPath, fileError, formatDate, indexLabel, indexTone, IndexState, isIndexing, isWebUrl,
  MAX_PDF_BYTES, OfficialDocument, titleFromFile,
} from "./documents";

const document = (is_validated: boolean, state: IndexState, searchable: number): OfficialDocument => ({
  id: 1, title: "Règlement", doc_type: "reglement", institution_id: null, source_url: null, is_validated,
  http_status: state === "source_inaccessible" ? 404 : null, created_at: "2027-01-01T09:00:00Z",
  last_fetched_at: null, last_changed_at: null, has_file: true,
  indexing: { state, chunks: searchable, searchable, indexed_at: null, error: null },
});

describe("documents officiels (SA-93, SA-94)", () => {
  it("dit ce que le chat peut faire du document", () => {
    expect(chatAvailability(document(false, "a_jour", 0))).toContain("Non publié");
    expect(chatAvailability(document(true, "jamais_indexe", 0))).toContain("ne peut pas encore");
    expect(chatAvailability(document(true, "modifie_depuis_indexation", 3))).toContain("ancienne indexation");
    expect(chatAvailability(document(true, "source_inaccessible", 0))).toContain("404");
    expect(chatAvailability(document(true, "a_jour", 3))).toBe("Le chat peut citer ce document.");
  });

  it("relit la liste tant qu'une indexation est en cours", () => {
    expect(isIndexing(undefined)).toBe(false);
    expect(isIndexing([document(true, "a_jour", 1), document(false, "erreur", 0)])).toBe(false);
    expect(isIndexing([document(true, "a_jour", 1), document(false, "en_cours", 0)])).toBe(true);
    expect(indexTone("erreur")).toBe("erreur");
    expect(chatAvailability(document(true, "erreur", 2))).toContain("ancienne indexation");
  });

  it("refuse un fichier qui n'est pas un PDF, vide ou trop lourd", () => {
    expect(fileError({ name: "a.docx", size: 10 })).toContain("PDF");
    expect(fileError({ name: "a.pdf", size: 0 })).toContain("vide");
    expect(fileError({ name: "a.pdf", size: MAX_PDF_BYTES + 1 })).toContain("10 Mio");
    expect(fileError({ name: "A.PDF", size: MAX_PDF_BYTES })).toBeNull();
  });

  it("propose un titre à partir du nom du fichier", () => {
    expect(titleFromFile("reglement-des_etudes.pdf")).toBe("reglement des etudes");
  });

  it("construit la pagination et le filtre", () => {
    expect(documentsPath("", 0)).toBe("/rag/documents?limit=20&offset=0");
    expect(documentsPath("attente", 2)).toBe("/rag/documents?limit=20&offset=40&is_validated=false");
    expect(documentsPath("publies", 0)).toContain("is_validated=true");
  });

  it("garde lisibles les valeurs inconnues et l'heure de Tunis", () => {
    expect(docTypeLabel("page_web")).toBe("page web");
    expect(indexLabel("nouveau")).toBe("nouveau");
    expect(indexTone("source_inaccessible")).toBe("erreur");
    expect(formatDate("2027-01-01T09:00:00")).toContain("10:00");
    expect(formatDate(null)).toBe("—");
    expect(isWebUrl("javascript:alert(1)")).toBe(false);
  });
});
