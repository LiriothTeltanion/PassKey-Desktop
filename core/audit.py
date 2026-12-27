"""
Audit and security analysis for the password manager.

Provides:
- Vault summary statistics (credential counts, categories, tags)
- Password reuse detection (heuristic, best-effort)
- Weak password detection (strength heuristics)
- Last update timestamps
- Security health score

Design:
- Read-only operations (never modifies vault).
- No secrets logged or returned (only metadata).
- Heuristic analysis (not cryptographically perfect).

Limitations:
- Password reuse detection is approximate (relies on plaintext comparison, requires unlocked vault).
- Weak password detection uses entropy heuristics (not a definitive measure).
- No breach database checks (offline tool).
"""

import logging
from typing import Dict, List, Any, Optional
from collections import Counter

from .models import Credentials, Settings
from .storage import is_vault_unlocked, get_credential
from .utils import validate_password_strength

logger = logging.getLogger(__name__)

# Estimated bits below which a password counts as weak.
WEAK_ENTROPY = 50
# Extra bits past this point do not offset a weak password elsewhere.
FULL_ENTROPY = 80


# ============================================================================
# VAULT STATISTICS
# ============================================================================

def get_vault_stats() -> Dict[str, Any]:
    """
    Returns summary statistics about the vault.
    
    Returns:
        dict with keys:
        - total_credentials: int
        - favorites_count: int
        - categories: dict {category_name: count}
        - tags: dict {tag_name: count}
        - most_recent_update: str (ISO timestamp) or None
    
    No secrets included. Safe to log or display.
    """
    total = Credentials.count_total()
    favorites = Credentials.count_favorites()
    most_recent = Credentials.get_most_recent_update()
    
    # Category distribution
    all_creds = Credentials.get_all()
    categories = Counter(c['category'] for c in all_creds)
    
    # Tag distribution
    tags = Counter()
    for c in all_creds:
        if c['tags']:
            tag_list = [t.strip() for t in c['tags'].split(',') if t.strip()]
            tags.update(tag_list)
    
    stats = {
        "total_credentials": total,
        "favorites_count": favorites,
        "categories": dict(categories),
        "tags": dict(tags),
        "most_recent_update": most_recent,
    }
    
    logger.debug("Vault stats generated.")
    return stats


# ============================================================================
# PASSWORD ANALYSIS
# ============================================================================

def analyze_password_strength(require_unlocked: bool = True) -> Dict[str, Any]:
    """
    Analyzes the strength of all passwords in the vault.
    
    Args:
        require_unlocked: If True, requires vault to be unlocked (to decrypt passwords).
    
    Returns:
        dict with keys:
        - strength_distribution: dict {strength_label: count}
        - weak_passwords: list of dicts {id, service_name, strength, entropy}
        - average_entropy: float
    
    Requires:
        Vault must be unlocked to decrypt passwords for analysis.
    
    Security:
        No plaintext passwords are logged or returned, only strength metrics.
    """
    if require_unlocked and not is_vault_unlocked():
        return {
            "error": "Vault must be unlocked to analyze password strength.",
            "strength_distribution": {},
            "weak_passwords": [],
            "average_entropy": 0.0,
        }
    
    all_creds = Credentials.get_all()
    strength_dist = Counter()
    weak_passwords = []
    total_entropy = 0.0
    analyzed_count = 0
    
    for cred in all_creds:
        # Decrypt password
        success, msg, decrypted_cred = get_credential(cred['id'], decrypt=True)
        if not success or decrypted_cred is None:
            continue
        
        password = decrypted_cred.get('password', '')
        if not password:
            continue
        
        # Analyze strength
        strength, entropy, feedback = validate_password_strength(password)
        strength_dist[strength] += 1
        total_entropy += entropy
        analyzed_count += 1
        
        # Flag weak passwords
        if entropy < WEAK_ENTROPY:
            weak_passwords.append({
                "id": cred['id'],
                "service_name": cred['service_name'],
                "strength": strength,
                "entropy": entropy,
            })
    
    average_entropy = total_entropy / analyzed_count if analyzed_count > 0 else 0.0
    
    result = {
        "strength_distribution": dict(strength_dist),
        "weak_passwords": weak_passwords,
        "average_entropy": round(average_entropy, 2),
    }
    
    logger.debug(f"Password strength analysis complete (analyzed {analyzed_count} passwords).")
    return result


def detect_password_reuse(require_unlocked: bool = True) -> Dict[str, Any]:
    """
    Detects password reuse across credentials.
    
    Args:
        require_unlocked: If True, requires vault to be unlocked (to decrypt passwords).
    
    Returns:
        dict with keys:
        - reused_count: int (number of passwords used more than once)
        - reused_passwords: list of dicts {password_hash, services: [service_name, ...]}
    
    Requires:
        Vault must be unlocked to decrypt passwords for comparison.
    
    Security:
        Returns only a hash of reused passwords (not plaintext).
        services list includes service names (safe to display).
    
    Limitations:
        This is a best-effort heuristic. Identical plaintext passwords are detected.
        No fuzzy matching (e.g., "password123" vs "password124" not detected).
    """
    if require_unlocked and not is_vault_unlocked():
        return {
            "error": "Vault must be unlocked to detect password reuse.",
            "reused_count": 0,
            "reused_passwords": [],
        }
    
    all_creds = Credentials.get_all()
    password_map: Dict[str, List[str]] = {}  # password → list of service names
    
    for cred in all_creds:
        # Decrypt password
        success, msg, decrypted_cred = get_credential(cred['id'], decrypt=True)
        if not success or decrypted_cred is None:
            continue
        
        password = decrypted_cred.get('password', '')
        if not password:
            continue
        
        if password not in password_map:
            password_map[password] = []
        password_map[password].append(cred['service_name'])
    
    # Find reused passwords (used by more than one service)
    reused = [
        {"password_hash": hash(pw), "services": services}
        for pw, services in password_map.items()
        if len(services) > 1
    ]
    
    result = {
        "reused_count": len(reused),
        "reused_passwords": reused,
    }
    
    logger.debug(f"Password reuse detection complete (found {len(reused)} reused passwords).")
    return result


# ============================================================================
# SECURITY HEALTH SCORE
# ============================================================================

def find_password_issues() -> Dict[str, Any]:
    """
    Lists the credentials whose password is weak or shared, most urgent first.

    Returns:
        dict with keys:
        - analyzed: int (passwords that could be read)
        - average_strength: float (0-1, each password capped at 80 bits)
        - issues: list of dicts {id, service_name, strength, entropy, weak, shared_with}

    Passwords are compared in memory during this call. Only labels, counts and
    service names are returned.
    """
    if not is_vault_unlocked():
        return {"analyzed": 0, "average_strength": 0.0, "issues": []}

    items: List[Dict[str, Any]] = []
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for cred in Credentials.get_all():
        success, _, decrypted = get_credential(cred['id'], decrypt=True)
        password = (decrypted or {}).get('password', '') if success else ''
        if not password:
            continue
        strength, entropy, _ = validate_password_strength(password)
        item = {
            "id": cred['id'],
            "service_name": cred['service_name'],
            "strength": strength,
            "entropy": entropy,
            "weak": entropy < WEAK_ENTROPY,
            "shared_with": [],
        }
        items.append(item)
        groups.setdefault(password, []).append(item)

    for group in groups.values():
        for item in group:
            item["shared_with"] = [other["service_name"] for other in group if other is not item]

    issues = [item for item in items if item["weak"] or item["shared_with"]]
    issues.sort(key=lambda item: (not (item["weak"] and item["shared_with"]),
                                  not item["shared_with"], item["entropy"]))
    capped = sum(min(item["entropy"], FULL_ENTROPY) for item in items)
    strength = capped / (len(items) * FULL_ENTROPY) if items else 0.0
    return {"analyzed": len(items), "average_strength": strength, "issues": issues}


def calculate_security_health_score() -> Dict[str, Any]:
    """
    Calculates an overall security health score for the vault.

    Returns:
        dict with keys:
        - score: int (0-100, higher is better)
        - factors: dict {factor_name: points}
        - recommendations: list of str (improvement suggestions)
        - analyzed: int (passwords included in the score)
        - issues: list (see find_password_issues)

    Scoring factors:
    - Average password strength (0-40 points, each password capped at 80 bits)
    - Share of items with a password of their own (0-35 points)
    - Share of items that are not weak (0-25 points)

    The number of saved items does not change the score.

    Requires:
        Vault must be unlocked for full analysis.
    """
    if not is_vault_unlocked():
        return {
            "error": "Vault must be unlocked to calculate security health score.",
            "score": 0,
            "factors": {},
            "recommendations": ["Unlock vault to analyze security health."],
            "analyzed": 0,
            "issues": [],
        }

    review = find_password_issues()
    analyzed, issues = review["analyzed"], review["issues"]
    if not analyzed:
        return {
            "score": 0,
            "factors": {},
            "recommendations": ["Add a credential to get a score."],
            "analyzed": 0,
            "issues": [],
        }

    shared = sum(1 for item in issues if item["shared_with"])
    weak = sum(1 for item in issues if item["weak"])
    factors = {
        "password_strength": int(review["average_strength"] * 40),
        "unique_passwords": int((analyzed - shared) / analyzed * 35),
        "no_weak_passwords": int((analyzed - weak) / analyzed * 25),
    }
    score = sum(factors.values())

    recommendations = []
    if shared:
        recommendations.append(f"Give every service its own password ({shared} items share one).")
    if weak:
        recommendations.append(f"Replace weak passwords ({weak} found).")
    if not recommendations:
        recommendations.append("No weak or reused passwords found.")

    logger.info("Security health score calculated.")
    return {
        "score": score,
        "factors": factors,
        "recommendations": recommendations,
        "analyzed": analyzed,
        "issues": issues,
    }


# ============================================================================
# AUDIT REPORT
# ============================================================================

def generate_audit_report() -> Dict[str, Any]:
    """
    Generates a comprehensive audit report for the vault.
    
    Returns:
        dict with keys:
        - stats: vault statistics
        - strength_analysis: password strength analysis
        - reuse_analysis: password reuse detection
        - health_score: security health score
    
    Requires:
        Vault must be unlocked for full report.
    
    This is the main entry point for audit operations.
    Combines all audit functions into a single report.
    """
    report = {
        "stats": get_vault_stats(),
        "strength_analysis": analyze_password_strength(),
        "reuse_analysis": detect_password_reuse(),
        "health_score": calculate_security_health_score(),
    }
    
    logger.info("Audit report generated.")
    return report
