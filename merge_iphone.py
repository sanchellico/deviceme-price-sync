"""Minimal normalize_model extracted from price_bot merge_iphone."""
import re


def normalize_model(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"\s+", " ", t)
    t = t.replace("**", "")
    t = re.sub(r"\b(\d+)\s+max\b", r"\1 pro max", t)
    t = re.sub(r"(\d+)\s*gb", r"\1", t)
    t = re.sub(r"(\d+)\s*tb", r"\1tb", t)
    t = re.sub(r"\(?\s*nano\s*\+?\s*esim\s*\)?", "", t)
    t = re.sub(r"\(?\s*sim\s*\+\s*esim\s*\)?", "", t)
    t = re.sub(r"\(?\s*esim\s*\)?", "", t)
    t = re.sub(r"\(?\s*2\s*sim\s*\)?", "", t)
    t = re.sub(r"\(?\s*dualsim\s*\)?", "", t)
    t = re.sub(r"[\U0001F1E0-\U0001F1FF]+", "", t)
    t = re.sub(r"[-–]\s*[\d.]+\s*$", "", t)
    t = re.sub(r"\b\d{4,6}\b\s*$", "", t)
    t = re.sub(r"\d+\.\d{3}\s*$", "", t)
    colors = {
        "midnight": "black",
        "space gray": "gray",
        "space grey": "gray",
        "starlight": "white",
        "sky blue": "skyblue",
    }
    for old, new in colors.items():
        t = t.replace(old, new)
    t = re.sub(r"\s+", " ", t).strip()
    return t
