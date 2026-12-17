"""Export du dossier de preuves (HTML imprimable en PDF) pour une plainte CNIL."""
from __future__ import annotations

import html
import os
import time

from . import gdpr, paths, templates
from .context import AppContext


def _d(ts) -> str:
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(ts)) if ts else "—"


def export_html(ctx: AppContext, path: str | None = None, only_overdue: bool = False) -> str:
    gdpr.refresh_deadlines(ctx)
    profile = gdpr.get_profile(ctx)
    sql = "SELECT * FROM requests WHERE sent_at IS NOT NULL"
    if only_overdue:
        sql += " AND status IN ('overdue','followed_up')"
    reqs = ctx.db.query(sql + " ORDER BY sent_at")
    esc = html.escape
    parts = [f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Dossier de preuves RGPD - {esc(profile.get('full_name', ''))}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:900px;margin:2em auto;color:#222;line-height:1.45}}
h1{{font-size:1.5em}} h2{{font-size:1.15em;margin-top:2em;border-bottom:1px solid #ccc}}
table{{border-collapse:collapse;width:100%;font-size:.9em}} td,th{{border:1px solid #ddd;padding:4px 6px;text-align:left}}
pre{{white-space:pre-wrap;background:#f6f6f6;padding:.8em;font-size:.85em}} .late{{color:#b00020;font-weight:600}}
@media print{{h2{{page-break-before:always}}}}</style></head><body>
<h1>Dossier de preuves : demandes d'exercice des droits RGPD</h1>
<p><b>Personne concernée :</b> {esc(profile.get('full_name', ''))} &lt;{esc(profile.get('email', ''))}&gt;<br>
<b>Généré le :</b> {_d(time.time())} par Effaceur</p>
<table><tr><th>Organisme</th><th>Adresse</th><th>Envoyée le</th><th>Échéance</th><th>Statut</th></tr>"""]
    for r in reqs:
        late = r["status"] in ("overdue", "followed_up")
        parts.append(f"<tr><td>{esc(r['target_name'])}</td><td>{esc(r['target_email'] or '')}</td>"
                     f"<td>{_d(r['sent_at'])}</td><td>{_d(r['due_at'])}</td>"
                     f"<td class='{'late' if late else ''}'>{esc(gdpr.STATUSES.get(r['status'], r['status']))}</td></tr>")
    parts.append("</table>")
    for r in reqs:
        parts.append(f"<h2>{esc(r['target_name'])}</h2><p>Envoyée le {_d(r['sent_at'])} à "
                     f"{esc(r['target_email'] or '(formulaire)')} – Message-ID : <code>{esc(r['message_id'] or '—')}</code>"
                     f"<br>Relances : {r['resend_count']} – Statut : <b>{esc(gdpr.STATUSES.get(r['status'], r['status']))}</b></p>"
                     f"<pre><b>{esc(r['subject'] or '')}</b>\n\n{esc(r['body'] or '')}</pre>")
        for rep in ctx.db.query("SELECT * FROM replies WHERE request_id=? ORDER BY ts", (r["id"],)):
            parts.append(f"<p><b>Réponse du {_d(rep['ts'])}</b> de {esc(rep['from_addr'] or '')} "
                         f"({esc(gdpr.STATUSES.get(rep['classification'], rep['classification'] or ''))})</p>"
                         f"<pre>{esc(rep['snippet'] or '')}</pre>")
        if r["status"] in ("overdue", "followed_up"):
            parts.append("<p><b>Texte de plainte proposé (cnil.fr/plaintes) :</b></p><pre>"
                         + esc(templates.cnil_complaint(profile, r["target_name"], r["sent_at"],
                                                        r["sent_at"] if r["resend_count"] else None)) + "</pre>")
    parts.append("</body></html>")
    path = path or os.path.join(paths.exports_dir(), f"preuves-rgpd-{time.strftime('%Y%m%d-%H%M')}.html")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
    return path


def export_csv(ctx: AppContext, path: str | None = None) -> str:
    import csv

    path = path or os.path.join(paths.exports_dir(), f"demandes-{time.strftime('%Y%m%d-%H%M')}.csv")
    rows = ctx.db.query("SELECT kind, target_name, target_email, status, created_at, sent_at, due_at, "
                        "last_reply_at, resend_count, notes FROM requests ORDER BY id")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["type", "organisme", "email", "statut", "créée", "envoyée", "échéance", "réponse", "relances", "notes"])
        for r in rows:
            w.writerow([r["kind"], r["target_name"], r["target_email"], gdpr.STATUSES.get(r["status"], r["status"]),
                        _d(r["created_at"]), _d(r["sent_at"]), _d(r["due_at"]), _d(r["last_reply_at"]),
                        r["resend_count"], r["notes"]])
    return path
