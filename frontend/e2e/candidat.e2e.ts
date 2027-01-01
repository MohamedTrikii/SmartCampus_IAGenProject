import { expect, test } from "@playwright/test";
import { ADMIN, addChoiceQuestion, ask, capture, createAccount, createSlot, openAs, PASSWORD } from "./outils";

const PROGRAM = "IIT-LIC-INFO"; // formation fictive du catalogue de test
const LONG_ANSWER =
  "Je veux devenir développeur : j'ai réalisé deux projets web au lycée, un site pour un club et une application de notes.";

test("visiteur → chat → compte → préinscription → QCM → rendez-vous → décision humaine", async ({ page, browser, request }) => {
  const interviewer = await createAccount(request, "entretien.parcours@exemple.tn", "Responsable Fictif", "interviewer");
  await createSlot(request, interviewer, 3, "Salle fictive 1");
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

  await test.step("il soumet sa préinscription, avec son consentement", async () => {
    await page.goto("/preinscription");
    await page.getByRole("button", { name: "Commencer ma préinscription" }).click();
    await page.getByLabel("Formation choisie").selectOption(PROGRAM);
    await page.getByRole("button", { name: "Enregistrer le brouillon et continuer" }).click();
    await page.getByLabel("(obligatoire)").fill("Bac obtenu");
    await page.getByRole("button", { name: "Voir le récapitulatif" }).click();
    const submit = page.getByRole("button", { name: "Soumettre ma préinscription" });
    await expect(submit).toBeDisabled();
    await page.locator("#consent").check();
    await capture(page, "2-preinscription-recapitulatif");
    await submit.click();
    const notice = page.getByRole("status").filter({ hasText: "soumise" });
    await expect(notice).toBeVisible();
    reference = (await notice.innerText()).match(/PRE-\d{4}-\d+/)![0];
  });

  await test.step("le QCM et le rendez-vous restent fermés avant l'examen du dossier", async () => {
    await page.goto("/qcm");
    await expect(page.getByRole("heading", { name: "QCM" })).toBeVisible();
    await expect(page.getByText("Chargement…")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Commencer le QCM" })).toHaveCount(0);
  });

  await test.step("un responsable examine le dossier et ouvre le QCM", async () => {
    const admin = await openAs(browser, ADMIN);
    await admin.goto("/gestion/dossiers");
    await admin.getByRole("button", { name: reference }).click();
    await admin.getByRole("button", { name: "Prendre en traitement" }).click();
    await admin.getByRole("button", { name: "Valider pour QCM" }).click();
    await expect(admin.getByText("en_traitement → en_attente_qcm")).toBeVisible();
    await capture(admin, "3-dossier-responsable");
    await admin.context().close();
  });

  await test.step("le candidat répond au QCM", async () => {
    await page.goto("/qcm");
    await page.getByRole("button", { name: "Commencer le QCM" }).click();
    for (let n = 1; n <= 5; n++) {
      await expect(page.getByText(`question ${n} sur 5`)).toBeVisible();
      const choice = page.getByLabel("Git", { exact: true });
      if (await choice.count()) {
        await capture(page, "4-qcm");
        await choice.check();
      } else {
        await page.getByLabel("Votre réponse").fill(LONG_ANSWER);
      }
      await page.getByRole("button", { name: "Valider ma réponse" }).click();
    }
    await expect(page.getByRole("heading", { name: "QCM terminé" })).toBeVisible();
  });

  await test.step("il réserve un rendez-vous", async () => {
    await page.getByRole("link", { name: "Choisir un rendez-vous" }).click();
    await page.getByRole("button", { name: "Salle fictive 1" }).click();
    await page.getByRole("button", { name: "Confirmer le rendez-vous" }).click();
    await expect(page.getByText("Rendez-vous demandé")).toBeVisible();
    await expect(page.getByText("Aucun rendez-vous à venir.")).toHaveCount(0);
    await capture(page, "5-rendez-vous");
  });

  await test.step("la décision est prise par une personne, puis visible par le candidat", async () => {
    const staff = await openAs(browser, interviewer);
    await staff.goto("/gestion/dossiers");
    await staff.getByRole("button", { name: reference }).click();
    await staff.getByPlaceholder("Commentaire").fill("Entretien fictif satisfaisant.");
    await staff.getByRole("button", { name: "Accepter", exact: true }).click();
    await expect(staff.getByText("entretien_planifie → acceptee")).toBeVisible();
    await staff.context().close();
    await page.goto("/preinscription");
    await expect(page.getByRole("listitem").filter({ hasText: reference })).toContainText(/accept/i);
  });
});
