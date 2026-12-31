"""Words that show what a page or button is for, by language of the website.

To support another language, add an entry. A check that depends on words is reported as not tested
on websites in any other language, never guessed.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Words:
    contact: str
    booking: str
    services: str
    about: str
    pricing: str
    reviews: str
    # What a button that starts an enquiry says.
    action: str


# Not log books, bookkeeping or book shops.
BOOK = r"(?<!log )(?<!log-)book(?!keep|s\b|let|shop|store)"

LANGUAGES = {
    "en": Words(
        contact=r"contact|get in touch|find us|enquir|inquir",
        booking=BOOK + r"|appointment|reserv|schedule (an?|your|now|online)\b",
        services=r"services?|treatments?|what we do|solutions|products|menu|practice areas"
        r"|our work",
        about=r"about|our (story|team)|meet the|who we are",
        pricing=r"pric(es?|ing)|fees|rates|packages",
        reviews=r"reviews?|testimonials?|case stud(y|ies)"
        r"|what our (clients|customers|patients) say",
        action=BOOK + r"|contact|call|quote|enquir|inquir|appointment|reserv|schedule|get started"
        r"|get in touch|order|buy|shop|free (trial|consultation|estimate)|request|message us"
        r"|sign up|join|donate",
    ),
    "de": Words(
        contact=r"kontakt(?!linse)|anfrage", booking=r"termin|buchen|reservier",
        services=r"leistungen|angebot|produkte|speisekarte", about=r"über uns|ueber-uns|team",
        pricing=r"preise|kosten", reviews=r"bewertungen|kundenstimmen|referenzen",
        action=r"kontakt(?!linse)|anrufen|termin|buchen|anfrage|angebot|bestellen|reservier|kaufen",
    ),
    "fr": Words(
        contact=r"contact|nous trouver", booking=r"rendez-vous|réserv|reserv",
        services=r"services|prestations|produits|carte", about=r"à propos|a-propos|équipe",
        pricing=r"tarifs?|prix", reviews=r"avis|témoignages|temoignages|références",
        action=r"contact|appel|rendez-vous|réserv|devis|command|achet|demand",
    ),
    "es": Words(
        contact=r"contact|encuéntranos", booking=r"cita|reserv", services=r"servicios|productos",
        about=r"nosotros|quiénes somos|equipo", pricing=r"precios|tarifas",
        reviews=r"reseñas|opiniones|testimonios",
        action=r"contact|llam|cita|reserv|presupuesto|compr|pedir|solicit",
    ),
    "it": Words(
        contact=r"contatt|dove siamo", booking=r"prenot|appuntamento",
        services=r"servizi|prodotti", about=r"chi siamo|su di noi", pricing=r"prezzi|tariffe",
        reviews=r"recensioni|testimonianze|dicono di noi",
        action=r"contatt|chiam|prenot|preventivo|acquist|ordin|richied",
    ),
    "nl": Words(
        contact=r"contact", booking=r"afspraak|reserv|boek", services=r"diensten|producten",
        about=r"over ons|over-ons|team", pricing=r"prijzen|tarieven",
        reviews=r"reviews|ervaringen|referenties",
        action=r"contact|bel |afspraak|reserv|boek|offerte|bestel|koop|aanvra",
    ),
}  # fmt: skip


# Buttons for existing customers. "Sign in or sign up" is no way to reach the business.
ACCOUNT = r"sign in|log ?in|my account|anmelden|einloggen|connexion|acceder|accedi|inloggen"


def words_for(language: str | None) -> Words | None:
    return LANGUAGES.get(re.split(r"[-_]", (language or "").strip().lower())[0])


def says(pattern: str, text: str) -> bool:
    """Whether a word of the text starts like one of the pattern's."""
    return re.search(rf"(?<!\w)({pattern})", text, re.IGNORECASE) is not None
