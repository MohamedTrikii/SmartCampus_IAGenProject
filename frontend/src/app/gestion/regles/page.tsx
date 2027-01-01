"use client";

import { useCallback, useEffect, useState } from "react";
import RoleGuard from "@/components/RoleGuard";
import { pageFor } from "@/lib/navigation";
import {
  canManageRule,
  conditionLabel,
  listEligibilityRules,
  listRuleProposals,
  Rule,
  RuleProposal,
  RuleProposals,
  saveProposal,
  setRuleActive,
} from "@/lib/regles";
import { useCurrentUser } from "@/lib/useCurrentUser";

const PATH = "/gestion/regles";

function Source({ url, text }: { url: string | null; text: string | null }) {
  return (
    <>
      {text && <p className="description-box">« {text} »</p>}
      {url && (
        <p className="muted">
          <a href={url} target="_blank" rel="noopener noreferrer">
            Vérifier sur la page officielle
          </a>
        </p>
      )}
    </>
  );
}

/** Conditions d'accès lues sur les sites : un responsable les valide avant qu'elles servent à l'orientation. */
export default function GestionReglesPage() {
  const { user } = useCurrentUser();
  const allowed = canManageRule(user?.role, "IIT") || canManageRule(user?.role, "ISB");
  const [data, setData] = useState<RuleProposals>();
  const [rules, setRules] = useState<Rule[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();

  const load = useCallback(async () => {
    const [proposals, existing] = await Promise.all([listRuleProposals(), listEligibilityRules()]);
    setData(proposals);
    setRules(existing);
  }, []);

  useEffect(() => {
    if (allowed) load().catch((e: Error) => setError(e.message));
  }, [allowed, load]);

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    setError(undefined);
    setNotice(undefined);
    try {
      await action();
      await load();
      setNotice(done);
    } catch (e) {
      setError(e instanceof Error ? e.message : "L'enregistrement a échoué.");
    } finally {
      setBusy(false);
    }
  }

  const proposalActions = (p: RuleProposal) =>
    p.replaces_rule_id ? (
      <button
        className="btn"
        disabled={busy}
        onClick={() => void run(() => saveProposal(p, true), `Règle mise à jour pour ${p.program_name}.`)}
      >
        Reprendre la condition du site
      </button>
    ) : (
      <>
        <button
          className="btn"
          disabled={busy}
          onClick={() => void run(() => saveProposal(p, true), `Règle publiée pour ${p.program_name}.`)}
        >
          Valider et publier
        </button>
        <button
          className="btn-secondary"
          disabled={busy}
          onClick={() => void run(() => saveProposal(p, false), `Proposition écartée pour ${p.program_name}.`)}
        >
          Écarter
        </button>
      </>
    );

  return (
    <RoleGuard audience={pageFor(PATH)!.audience} path={PATH}>
      <main className="admin-shell">
        <section className="panel-card">
          <h1>Règles d&apos;orientation</h1>
          <p className="muted">
            Conditions d&apos;accès lues sur les sites officiels. Elles ne servent à l&apos;orientation qu&apos;après
            votre validation. Le résultat reste indicatif : la décision d&apos;admission appartient à l&apos;établissement.
          </p>
          {error && <p className="error" role="alert">{error}</p>}
          <div role="status">{notice && <p className="notice">{notice}</p>}</div>
        </section>

        <section className="panel-card">
          <h2>À valider{data ? ` (${data.proposals.length})` : ""}</h2>
          {data?.proposals.length === 0 && <p className="muted">Aucune proposition en attente.</p>}
          {data?.proposals.map((p) => (
            <article key={`${p.program_code}-${p.field}`} className="course-editor" aria-label={p.program_name}>
              <h3>
                <span className="badge">{p.institution_code}</span> {p.program_name}
              </h3>
              <p>{conditionLabel(p)}</p>
              {p.replaces_rule_id && (
                <p>
                  <span className="badge warn">Différente de la règle enregistrée</span>{" "}
                  {conditionLabel({ ...p, value: p.current_value })}
                </p>
              )}
              <Source url={p.source_url} text={p.source_text} />
              <div className="sync-actions">{proposalActions(p)}</div>
            </article>
          ))}
        </section>

        <section className="panel-card">
          <h2>Règles enregistrées ({rules.length})</h2>
          {rules.length === 0 && <p className="muted">Aucune règle : l&apos;orientation ne peut encore rien conclure.</p>}
          {rules.map((rule) => (
            <article key={rule.id} className="course-editor" aria-label={rule.name}>
              <h3>
                {rule.name}{" "}
                <span className={`badge ${rule.is_active ? "ok" : "neutral"}`}>{rule.is_active ? "Publiée" : "Inactive"}</span>
              </h3>
              <p>{conditionLabel(rule)}</p>
              {canManageRule(user?.role, rule.institution_code) && (
                <div className="sync-actions">
                  <button
                    className="btn-secondary"
                    disabled={busy}
                    onClick={() =>
                      void run(
                        () => setRuleActive(rule, !rule.is_active),
                        rule.is_active ? `Règle désactivée : ${rule.name}.` : `Règle publiée : ${rule.name}.`,
                      )
                    }
                  >
                    {rule.is_active ? "Désactiver" : "Publier"}
                  </button>
                </div>
              )}
            </article>
          ))}
        </section>

        {data && data.manual.length > 0 && (
          <section className="panel-card">
            <h2>Sans condition exploitable ({data.manual.length})</h2>
            <p className="muted">
              Ces pages ne donnent pas de section de bac ni de moyenne : l&apos;orientation continue d&apos;afficher
              « conditions non renseignées » pour ces formations.
            </p>
            {data.manual.map((m) => (
              <details key={m.program_code}>
                <summary>
                  {m.institution_code} · {m.program_name}
                </summary>
                <Source url={m.source_url} text={m.source_text} />
              </details>
            ))}
          </section>
        )}
      </main>
    </RoleGuard>
  );
}
