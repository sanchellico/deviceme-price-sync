"""Match keys for iPhone WooCommerce products (shared with price sync)."""
import re

from merge_iphone import normalize_model


def normalize_wp_product_name(name: str) -> str:
    n = name.strip()
    if re.match(r"^iPhone Air\b", n, re.I):
        n = re.sub(r"^iPhone Air\b", "iPhone 17 Air", n, flags=re.I)
    return n


def normalize_sim(sim: str) -> str:
    if sim in ("esim", "sim+esim", "dualsim"):
        return sim
    return "sim+esim"


def infer_wp_sim(name: str) -> str:
    low = name.lower()
    if re.search(r"nano\s*[-+]?\s*esim|sim\s*\+\s*esim|nano-sim\s*\+\s*esim", low):
        return "sim+esim"
    if "esim" in low or "e sim" in low:
        return "esim"
    if "dualsim" in low or "dual sim" in low:
        return "dualsim"
    if re.search(r"\biphone\s+1[67]\b", low):
        return "sim+esim"
    return ""


# Legend from DeviceMe retail channel posts:
# 🇺🇸🇯🇵🇦🇪 eSim | 🇪🇺🇦🇺🇭🇰🇮🇳🇬🇧🇰🇷 nanoSim+eSim | 🇨🇳 dualSim
ESIM_FLAGS = ("🇯🇵", "🇺🇸", "🇦🇪", "🇨🇦")
NANO_ESIM_FLAGS = ("🇪🇺", "🇦🇺", "🇭🇰", "🇮🇳", "🇬🇧", "🇰🇷")
DUAL_FLAGS = ("🇨🇳",)


def infer_channel_sim(line: str) -> str:
    """Infer SIM type from a retail channel price line (flags + keywords)."""
    low = line.lower()
    if re.search(r"nano\s*[-+]?\s*esim|sim\s*\+\s*esim", low):
        return "sim+esim"
    if any(f in line for f in DUAL_FLAGS) or "dualsim" in low or "dual sim" in low:
        return "dualsim"
    if any(f in line for f in ESIM_FLAGS):
        return "esim"
    if any(f in line for f in NANO_ESIM_FLAGS):
        return "sim+esim"
    if re.search(r"\besim\b|e\s*sim", low):
        return "esim"
    return "sim+esim"


def iphone_match_key(text: str, sim: str = "") -> str:
    t = normalize_wp_product_name(text).lower().strip()
    if not t.startswith("iphone"):
        t = "iphone " + t
    t = re.sub(r"\s*esim\s*", " ", t)
    t = re.sub(r"\s*dual\s*sim\s*", " ", t)
    t = re.sub(r"\s*nano\s*\+?\s*esim\s*", " ", t)
    t = t.replace("cosmic orange", "orange")
    t = re.sub(r"\bburgundy\b", "burg", t)
    t = t.replace("deep blue", "blue")
    t = t.replace("mist blue", "blue")
    t = t.replace("glacier", "blue")
    t = t.replace("sky mist blue", "blue")
    t = t.replace("sky blue", "blue")
    t = t.replace("light gold", "gold")
    t = t.replace("cloud white", "white")
    t = t.replace("space black", "black")
    t = t.replace("soft pink", "pink")
    t = t.replace("desert titanium", "desert")
    t = t.replace("black titanium", "black")
    t = t.replace("natural titanium", "natural")
    t = t.replace("white titanium", "white")
    t = re.sub(r"\b(\d+)e\b", r"\1e", t)
    model = normalize_model(t)
    sim_key = normalize_sim(sim) if sim else infer_wp_sim(text)
    return f"{model}|{sim_key}"


def model_key_from_match_key(match_key: str) -> str:
    return match_key.split("|", 1)[0]


def sim_from_match_key(match_key: str) -> str:
    return match_key.split("|", 1)[1] if "|" in match_key else ""


def sim_priority(sim: str) -> int:
    return {"sim+esim": 0, "dualsim": 1, "esim": 2, "": 3}.get(sim, 4)
