"""Modèles de demandes RGPD (anglais pour l'international, français pour les sociétés françaises)."""
from __future__ import annotations

import time

PROFILE_FIELDS = {
    "full_name": "Nom complet",
    "other_names": "Autres noms (nom de naissance, sans accents…)",
    "email": "Email principal",
    "other_emails": "Autres emails utilisés",
    "phone": "Téléphone",
    "other_phones": "Autres téléphones",
    "address": "Adresse",
    "postal_code": "Code postal",
    "city": "Ville",
    "country": "Pays",
    "previous_addresses": "Anciennes adresses",
}


def _id_block(p: dict, lang: str) -> str:
    labels = {
        "en": {"full_name": "Full name", "other_names": "Also known as", "email": "Email",
               "other_emails": "Other emails used", "phone": "Phone", "other_phones": "Other phone numbers",
               "address": "Address", "previous_addresses": "Previous addresses"},
        "fr": {"full_name": "Nom et prénom", "other_names": "Autres noms", "email": "Email",
               "other_emails": "Autres emails utilisés", "phone": "Téléphone",
               "other_phones": "Autres téléphones", "address": "Adresse",
               "previous_addresses": "Anciennes adresses"},
    }[lang]
    addr = ", ".join(x for x in [p.get("address", ""), " ".join(x for x in [p.get("postal_code", ""),
                                                                           p.get("city", "")] if x),
                                 p.get("country", "")] if x)
    values = dict(p, address=addr)
    lines = [f"- {labels[k]}: {values[k]}" if lang == "en" else f"- {labels[k]} : {values[k]}"
             for k in labels if values.get(k)]
    return "\n".join(lines)


ERASURE = {
    "en": {
        "subject": "GDPR erasure and objection request (Art. 17 & 21)",
        "body": """To the Data Protection Officer of {target},

I am a resident of the European Union and I am exercising my rights under the General Data Protection Regulation (GDPR).

1. OBJECTION (Article 21(2) and 21(3)): I object to any processing of my personal data for direct marketing purposes, including profiling and the sale, rental or sharing of my data with partners or clients. This right is absolute.

2. ERASURE (Article 17(1)(a), (b), (c) and (d)): I request the erasure of all personal data you hold about me, without undue delay.

3. NOTIFICATION OF RECIPIENTS (Article 19): Please notify every recipient to whom my data was disclosed of this erasure, and tell me who those recipients are.

4. SOURCE (Article 14(2)(f) / 15(1)(g)): Please tell me from which source you obtained my data.

To help you locate my records:
{identity}

Please use these details only to process this request. I will not send an identity document unless you demonstrate reasonable doubts about my identity (Article 12(6)).

Under Article 12(3) you must reply within one month of receipt. Without a satisfactory answer within that time, I will lodge a complaint with the French data protection authority (CNIL) under Article 77.

Kind regards,
{name}
{date}
""",
    },
    "fr": {
        "subject": "Opposition et demande d'effacement de mes données (art. 17 et 21 du RGPD)",
        "body": """À l'attention du délégué à la protection des données de {target},

En application de l'article 21.2 et 21.3 du RGPD, je m'oppose à tout traitement de mes données personnelles à des fins de prospection, y compris le profilage, la cession, la location ou la transmission de mes données à des partenaires.

En application de l'article 17.1 du RGPD, je vous demande d'effacer sans délai l'ensemble des données personnelles me concernant.

Conformément à l'article 19 du RGPD, je vous demande de notifier cet effacement à tous les destinataires de mes données et de m'indiquer qui ils sont. Je vous demande également de m'indiquer l'origine de ces données (articles 14 et 15 du RGPD).

Éléments permettant de me retrouver dans vos fichiers :
{identity}

Ces informations ne doivent servir qu'au traitement de cette demande. Je ne fournirai pas de pièce d'identité sauf doute raisonnable et motivé sur mon identité (article 12.6).

Vous disposez d'un délai d'un mois pour répondre (article 12.3). À défaut de réponse satisfaisante, j'adresserai une réclamation à la CNIL (article 77).

Cordialement,
{name}
{date}
""",
    },
}

FOLLOW_UP = {
    "en": {
        "subject": "REMINDER - GDPR request of {sent} still unanswered",
        "body": """To the Data Protection Officer of {target},

On {sent} I sent you a request to erase my personal data and to stop processing it for marketing purposes (GDPR Articles 17 and 21). The one-month deadline of Article 12(3) has expired without a satisfactory answer.

Please comply within 15 days. Otherwise I will lodge a complaint with the CNIL, attaching this correspondence.

My details:
{identity}

{name}
{date}
""",
    },
    "fr": {
        "subject": "RELANCE - demande RGPD du {sent} restée sans réponse",
        "body": """À l'attention du délégué à la protection des données de {target},

Le {sent}, je vous ai adressé une demande d'effacement de mes données et d'opposition à leur utilisation à des fins de prospection (articles 17 et 21 du RGPD). Le délai d'un mois prévu à l'article 12.3 est dépassé sans réponse satisfaisante.

Je vous demande d'y donner suite sous 15 jours. À défaut, je saisirai la CNIL en joignant cet échange.

Mes coordonnées :
{identity}

{name}
{date}
""",
    },
}

ACCESS = {
    "fr": {
        "subject": "Demande d'accès à mes données personnelles (art. 15 du RGPD)",
        "body": """À l'attention du délégué à la protection des données de {target},

En application de l'article 15 du RGPD, je vous prie de me communiquer une copie de l'ensemble des données me concernant, leur origine, les finalités du traitement, les destinataires et la durée de conservation.

Éléments permettant de me retrouver :
{identity}

Vous disposez d'un délai d'un mois pour répondre (article 12.3).

Cordialement,
{name}
{date}
""",
    },
    "en": {
        "subject": "GDPR data access request (Art. 15)",
        "body": """To the Data Protection Officer of {target},

Under Article 15 GDPR, please send me a copy of all personal data you hold about me, its source, the purposes of processing, the recipients and the retention period.

To help you locate my records:
{identity}

You must reply within one month (Article 12(3)).

Kind regards,
{name}
{date}
""",
    },
}

KINDS = {"erasure": ERASURE, "followup": FOLLOW_UP, "access": ACCESS}


def render(kind: str, lang: str, profile: dict, target: str, sent_ts: float | None = None) -> tuple[str, str]:
    tpl = KINDS[kind][lang if lang in KINDS[kind] else "en"]
    fmt_date = "%d/%m/%Y" if lang == "fr" else "%Y-%m-%d"
    values = {
        "target": target,
        "identity": _id_block(profile, lang if lang in ("en", "fr") else "en"),
        "name": profile.get("full_name", ""),
        "date": time.strftime(fmt_date),
        "sent": time.strftime(fmt_date, time.localtime(sent_ts)) if sent_ts else "",
    }
    return tpl["subject"].format(**values), tpl["body"].format(**values)


def cnil_complaint(profile: dict, target: str, sent_ts: float, followup_ts: float | None) -> str:
    """Texte prêt à coller dans le formulaire de plainte en ligne de la CNIL."""
    d = lambda ts: time.strftime("%d/%m/%Y", time.localtime(ts))  # noqa: E731
    relance = f" puis une relance le {d(followup_ts)}" if followup_ts else ""
    return (f"J'ai adressé le {d(sent_ts)} à la société {target} une demande d'effacement (article 17 du RGPD) "
            f"et d'opposition à la prospection (article 21){relance}, par email à son adresse dédiée à la "
            f"protection des données. Le délai d'un mois prévu par l'article 12.3 est expiré sans réponse "
            f"satisfaisante. Je demande à la CNIL d'intervenir pour que mes données soient effacées et que "
            f"leur transmission à des tiers cesse. Pièces jointes : copie de la demande et de la relance "
            f"(export Effaceur).\n\n{profile.get('full_name', '')}")
