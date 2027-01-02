import { expect, test } from "@playwright/test";
import {
  ADMIN,
  addChoiceQuestion,
  ask,
  capture,
  createAccount,
  createSlot,
  makePdf,
  openAs,
  PASSWORD,
} from "./outils";

const PROGRAM = "IIT-LIC-INFO"; // formation fictive du catalogue de test
const LONG_ANSWER =
  "Je veux devenir développeur : j'ai réalisé deux projets web au lycée, un site pour un club et une application de notes.";

test("visiteur → chat → compte → préinscription → QCM → rendez-vous → décision humaine", async ({ page, browser, request }) => {
  let candidatePage = page;
  const interviewer = await createAccount(request, "entretien.parcours@exemple.tn", "Responsable Fictif", "interviewer");
  await createSlot(request, interviewer, 3, "Salle fictive 1");
  await createSlot(request, interviewer, 4, "Salle fictive 2");
  await addChoiceQuestion(request, PROGRAM);
  let reference = "";

  await test.step("le visiteur consulte une formation ; une donnée absente n'est jamais inventée", async () => {
    await page.goto("/formations");
    await page.getByRole("link", { name: /Licence en informatique/ }).first().click();
    await expect(page.getByRole("heading", { name: /Licence en informatique/ })).toBeVisible();
    await expect(page.getByText(/non communiqué/i).first()).toBeVisible();
  });

  await test.step("le visiteur discute sans compte, puis est invité à en créer un", async () => {
    await page.goto("/");
    await ask(page, "Bonjour, quelles formations en informatique proposez-vous ?");
    await expect(page.getByText("il faut un compte candidat")).toHaveCount(0);
    await ask(page, "Je veux me préinscrire");
    await expect(page.getByText("il faut un compte candidat")).toBeVisible();
    await capture(page, "1-chat-connexion-demandee");
  });

  await test.step("après l'inscription, la même conversation reprend", async () => {
    await page.getByRole("link", { name: "Créer un compte" }).last().click();
    await page.getByLabel("Nom complet").fill("Candidat Fictif");
    await page.getByLabel("Email").fill("candidat.parcours@exemple.tn");
    await page.getByLabel("Mot de passe (8 caractères minimum)").fill(PASSWORD);
    await page.getByLabel("Confirmer le mot de passe").fill(PASSWORD);
    await page.getByRole("button", { name: "Créer mon compte" }).click();
    await expect(page.getByText("la discussion continue ici")).toBeVisible();
    await expect(page.locator(".bubble.user")).toHaveText([/quelles formations en informatique/, "Je veux me préinscrire"]);
  });

  await test.step("il sauvegarde son brouillon, reprend sa session et soumet sa préinscription", async () => {
    await page.goto("/preinscription");
    await page.getByRole("button", { name: "Commencer ma préinscription" }).click();
    await page.getByLabel("Formation choisie").selectOption(PROGRAM);
    await page.getByRole("button", { name: "Enregistrer le brouillon et continuer" }).click();
    await page.getByLabel("(obligatoire)").fill("Bac obtenu");
    await page.locator("#draft-consent").check();
    await page.getByRole("button", { name: "Sauvegarder et voir le récapitulatif" }).click();

    candidatePage = await openAs(browser, {
      email: "candidat.parcours@exemple.tn",
      password: PASSWORD,
    });
    await candidatePage.goto("/preinscription");
    await candidatePage.getByRole("button", { name: "Continuer" }).click();
    await candidatePage.getByRole("button", { name: "Continuer" }).click();
    await expect(candidatePage.getByLabel("(obligatoire)")).toHaveValue("Bac obtenu");
    await candidatePage.getByRole("button", { name: "Sauvegarder et voir le récapitulatif" }).click();
    await candidatePage.getByLabel("Diplôme", { exact: true }).setInputFiles({
      name: "diplome.pdf",
      mimeType: "application/pdf",
      buffer: makePdf("Diplome fictif"),
    });
    await expect(candidatePage.getByText(/diplome\.pdf/)).toBeVisible();

    const submit = candidatePage.getByRole("button", { name: "Soumettre ma préinscription" });
    await expect(submit).toBeDisabled();
    await candidatePage.locator("#consent").check();
    await capture(candidatePage, "2-preinscription-recapitulatif");
    await submit.click();
    const notice = candidatePage.getByRole("status").filter({ hasText: "soumise" });
    await expect(notice).toBeVisible();
    reference = (await notice.innerText()).match(/PRE-\d{4}-\d+/)![0];
  });

  await test.step("le QCM et le rendez-vous restent fermés avant l'examen du dossier", async () => {
    await candidatePage.goto("/qcm");
    await expect(candidatePage.getByRole("heading", { name: "QCM" })).toBeVisible();
    await expect(candidatePage.getByText("Chargement…")).toHaveCount(0);
    await expect(candidatePage.getByRole("button", { name: "Commencer le QCM" })).toHaveCount(0);
  });

  await test.step("un responsable examine le dossier et ouvre le QCM", async () => {
    const admin = await openAs(browser, ADMIN);
    await admin.goto("/gestion/dossiers");
    await admin.getByRole("button", { name: reference }).click();
    await expect(admin.getByText("diplome.pdf")).toBeVisible();
    const [download] = await Promise.all([
      admin.waitForEvent("download"),
      admin.getByRole("button", { name: "Télécharger" }).click(),
    ]);
    expect(download.suggestedFilename()).toBe("diplome.pdf");
    await admin.getByRole("button", { name: "Prendre en traitement" }).click();
    await admin.getByRole("button", { name: "Valider pour QCM" }).click();
    await expect(admin.getByText("en_traitement → en_attente_qcm")).toBeVisible();
    await capture(admin, "3-dossier-responsable");
    await admin.context().close();
  });

  await test.step("le candidat est prévenu dans son espace", async () => {
    await candidatePage.goto("/mon-espace");
    await expect(candidatePage.getByRole("heading", { name: "Notifications (2 nouvelles)" })).toBeVisible();
    await candidatePage.getByText(`Dossier ${reference} : votre QCM est ouvert`).click();
    await candidatePage.getByRole("button", { name: "Tout marquer comme lu" }).click();
    await expect(candidatePage.getByRole("heading", { name: "Notifications", exact: true })).toBeVisible();
    await candidatePage.getByRole("link", { name: "Ouvrir" }).click();
    await expect(candidatePage).toHaveURL(/\/qcm$/);
  });

  await test.step("le candidat répond au QCM", async () => {
    await candidatePage.goto("/qcm");
    await candidatePage.getByRole("button", { name: "Commencer le QCM" }).click();
    for (let n = 1; n <= 5; n++) {
      await expect(candidatePage.getByText(`question ${n} sur 5`)).toBeVisible();
      const choice = candidatePage.getByLabel("Git", { exact: true });
      if (await choice.count()) {
        await capture(candidatePage, "4-qcm");
        await choice.check();
      } else {
        await candidatePage.getByLabel("Votre réponse").fill(LONG_ANSWER);
      }
      await candidatePage.getByRole("button", { name: "Valider ma réponse" }).click();
    }
    await expect(candidatePage.getByRole("heading", { name: "QCM terminé" })).toBeVisible();
  });

  await test.step("il réserve un rendez-vous", async () => {
    await candidatePage.getByRole("link", { name: "Choisir un rendez-vous" }).click();
    await candidatePage.getByRole("button", { name: "Salle fictive 1" }).click();
    await candidatePage.getByRole("button", { name: "Confirmer le rendez-vous" }).click();
    await expect(candidatePage.getByText("Rendez-vous demandé")).toBeVisible();
    await expect(candidatePage.getByText("Aucun rendez-vous à venir.")).toHaveCount(0);
    await capture(candidatePage, "5-rendez-vous");
  });

  await test.step("il change la date, annule, puis réserve à nouveau", async () => {
    await candidatePage.getByRole("button", { name: "Changer la date" }).click();
    await expect(candidatePage.getByRole("heading", { name: "Choisir la nouvelle date" })).toBeVisible();
    await candidatePage.getByRole("button", { name: "Salle fictive 2" }).click();
    await candidatePage.getByRole("button", { name: "Confirmer la nouvelle date" }).click();
    await expect(candidatePage.getByRole("status")).toContainText("Rendez-vous déplacé");
    await expect(candidatePage.getByText("Salle fictive 2")).toBeVisible();

    await candidatePage.getByRole("button", { name: "Annuler le rendez-vous" }).click();
    await candidatePage.getByLabel("Raison (facultatif)").fill("Examen le même jour");
    await candidatePage.getByRole("button", { name: "Oui, annuler" }).click();
    await expect(candidatePage.getByRole("status")).toContainText("Rendez-vous annulé");
    await expect(candidatePage.getByText("Aucun rendez-vous à venir.")).toBeVisible();

    await candidatePage.getByRole("button", { name: "Salle fictive 1" }).click();
    await candidatePage.getByRole("button", { name: "Confirmer le rendez-vous" }).click();
    await expect(candidatePage.getByRole("status")).toContainText("Rendez-vous demandé");
  });

  await test.step("la décision est prise par une personne, puis visible par le candidat", async () => {
    const staff = await openAs(browser, interviewer);
    await staff.goto("/gestion/dossiers");
    await staff.getByRole("button", { name: reference }).click();
    await staff.getByPlaceholder("Commentaire").fill("Entretien fictif satisfaisant.");
    await staff.getByRole("button", { name: "Accepter", exact: true }).click();
    await expect(staff.getByText("entretien_planifie → acceptee")).toBeVisible();
    await staff.context().close();
    await candidatePage.goto("/preinscription");
    await expect(candidatePage.getByRole("listitem").filter({ hasText: reference })).toContainText(/accept/i);
  });
});
