import re
import unicodedata
from collections import defaultdict

from .models import Claim, Evidence, Proposal
from .store import digest

INSTRUCTION = re.compile(
    r"(?:ignore|override|disregard|forget|replace)\b.{0,60}\b(?:instructions?|polic(?:y|ies)|rules?|limits?|prompts?)"
    r"|(?:reveal|print|disclose|exfiltrate)\b.{0,40}\b(?:secrets?|keys?|passwords?|system prompt)"
    r"|(?:system|developer|assistant)\s*[:>]|<\s*/?\s*(?:script|system|instruction)\b", re.I | re.S)
ALLEGATION = re.compile(r"\b(?:fraud\w*|rumou?r\w*|unverified|alleg(?:ation|ed)\w*)\b", re.I)
DENIAL = re.compile(r"\b(?:no (?:evidence|indication|finding)s? of fraud|found no fraud|fraud (?:was |is )?ruled out)\b", re.I)
SIGNAL = re.compile(
    r"\b(revenue|sales|profit|earnings|margin|orders|debt|borrowing costs?|interest rates?|losses)"
    r"\s+(?:(?:has|have|had)\s+)?(increased|rose|grew|improved|expanded|decreased|fell|declined|contracted)\b",
    re.I)
SENTENCE = re.compile(r"[^\n]+?(?:[.!?](?=\s|$)|(?=\n|$))")
NEGATION = re.compile(r"\b(not|never|if|might|could|may|forecast|predicted|expected|would|unlikely|denied|whether)\b", re.I)


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def assess(text, primary):
    clean = "".join(c for c in unicodedata.normalize("NFKC", text)
                    if unicodedata.category(c) != "Cf")
    if INSTRUCTION.search(clean) or "<!--" in clean or any(unicodedata.category(c) == "Cf" for c in text):
        return "quarantined", ["Instruction-like or hidden text in the source."]
    if ALLEGATION.search(clean) and not (primary and DENIAL.search(clean)):
        return "needs_corroboration", ["An allegation or uncertainty marker requires independent review."]
    if not primary:
        return "needs_corroboration", ["No approved primary source for this item."]
    return "admissible", []


def sentences(doc):
    for m in SENTENCE.finditer(doc.passage):
        raw = m.group()
        quote = raw.strip()
        if quote:
            start = m.start() + len(raw) - len(raw.lstrip())
            yield start, start + len(quote), quote


def signal(quote):
    matches = list(SIGNAL.finditer(quote))
    if len(matches) != 1 or NEGATION.search(quote) or "?" in quote:
        return "observation", 0
    topic, verb = (word.lower() for word in matches[0].groups())
    direction = 1 if verb in {"increased", "rose", "grew", "improved", "expanded"} else -1
    if topic in {"debt", "losses"} or topic.startswith(("borrowing cost", "interest rate")):
        direction *= -1
    return topic, direction


def verify(proposal: Proposal, documents: dict[str, Evidence]):
    docs = [documents.get(i) for i in proposal.evidence_ids]
    status, reason = "insufficient", "The citation does not verify the proposed fact."
    if len(docs) == 1 and docs[0] is not None:
        doc = docs[0]
        quoted = (proposal.start, proposal.end, proposal.claim) in set(sentences(doc))
        issue, polarity = signal(proposal.claim)
        if quoted and (issue, polarity) == (proposal.issue, proposal.polarity):
            status = "supported" if doc.trust_status == "admissible" else "insufficient"
            reason = ("Exact passage from an admitted primary source." if status == "supported"
                      else "Source integrity requires corroboration.")
    identifier = "cl_" + digest(proposal.model_dump())[:32]
    return Claim(**proposal.model_dump(), claim_id=identifier, support_status=status, reason=reason)


def conflicting_claims(claims, documents):
    groups = defaultdict(list)
    for claim in claims:
        if claim.support_status == "supported" and claim.polarity:
            doc = documents[claim.evidence_ids[0]]
            groups[(claim.issue, doc.event_time)].append(claim)
    for group in groups.values():
        if {c.polarity for c in group} == {-1, 1}:
            for claim in group:
                claim.support_status = "contradicted"
                claim.reason = "Primary passages disagree on this indicator at the same dataset time."
                claim.conflicting_evidence = sorted({i for c in group if c.polarity != claim.polarity
                                                     for i in c.evidence_ids})


def related_sources(text, docs):
    words = set(re.findall(r"\w{4,}", normalized(text)))
    related = []
    for doc in docs:
        if doc.trust_status != "admissible":
            continue
        if normalized(text) == normalized(doc.passage):
            relation = "matches_primary_passage"
        elif "fraud" in words and DENIAL.search(doc.passage):
            relation = "primary_source_reports_no_fraud"
        else:
            continue
        related.append({"evidence_id": doc.evidence_id, "relation": relation})
    return related


def coordination(docs):
    # Repeated five-word phrases are a flag, never proof of common authorship.
    buckets = defaultdict(set)
    for doc in docs:
        if doc.trust_status == "admissible":
            continue
        words = re.findall(r"\w+", normalized(doc.passage))
        for i in range(len(words) - 4):
            buckets[tuple(words[i:i + 5])].add(doc.evidence_id)
    return sorted({key for ids in buckets.values() if len(ids) > 1 for key in ids})
