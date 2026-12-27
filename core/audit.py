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
        if entropy < 50:  # Threshold for "weak"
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

def calculate_security_health_score() -> Dict[str, Any]:
    """
    Calculates an overall security health score for the vault.
    
    Returns:
        dict with keys:
        - score: int (0-100, higher is better)
        - factors: dict {factor_name: points}
        - recommendations: list of str (improvement suggestions)
    
    Scoring factors:
    - Average password entropy (0-40 points)
    - Password reuse penalty (-5 points per reused password)
    - Weak password penalty (-2 points per weak password)
    - Vault size bonus (+10 points if > 10 credentials, capped at 20)
    
    Requires:
        Vault must be unlocked for full analysis.
    """
    if not is_vault_unlocked():
        return {
            "error": "Vault must be unlocked to calculate security health score.",
            "score": 0,
            "factors": {},
            "recommendations": ["Unlock vault to analyze security health."],
        }
    
    factors = {}
    recommendations = []
    
    # Analyze password strength
    strength_analysis = analyze_password_strength()
    avg_entropy = strength_analysis.get('average_entropy', 0)
    weak_passwords = strength_analysis.get('weak_passwords', [])
    
    # Detect password reuse
    reuse_analysis = detect_password_reuse()
    reused_count = reuse_analysis.get('reused_count', 0)
    
    # Vault stats
    stats = get_vault_stats()
    total_creds = stats['total_credentials']
    
    # Scoring
    # Factor 1: Average entropy (0-40 points, capped at entropy 80)
    entropy_score = min(int((avg_entropy / 80) * 40), 40)
    factors['average_entropy'] = entropy_score
    
    # Factor 2: Password reuse penalty (-5 per reused)
    reuse_penalty = min(reused_count * 5, 30)  # Cap at -30
    factors['password_reuse_penalty'] = -reuse_penalty
    
    # Factor 3: Weak password penalty (-2 per weak)
    weak_penalty = min(len(weak_passwords) * 2, 20)  # Cap at -20
    factors['weak_password_penalty'] = -weak_penalty
    
    # Factor 4: Vault size bonus (+10 if > 10 creds, capped at 20)
    size_bonus = min(max(total_creds - 10, 0), 10)
    factors['vault_size_bonus'] = size_bonus
    
    # Total score (capped at 0-100)
    score = entropy_score - reuse_penalty - weak_penalty + size_bonus
    score = max(0, min(score, 100))
    
    # Recommendations
    if avg_entropy < 50:
        recommendations.append("Improve password strength (use longer, more complex passwords).")
    if reused_count > 0:
        recommendations.append(f"Eliminate password reuse ({reused_count} passwords reused).")
    if len(weak_passwords) > 0:
        recommendations.append(f"Strengthen weak passwords ({len(weak_passwords)} weak passwords found).")
    if total_creds < 10:
        recommendations.append("Add more credentials to the vault (demonstrates regular use).")
    
    if score >= 80:
        recommendations.append("Excellent security posture! Keep it up.")
    elif score >= 60:
        recommendations.append("Good security. Consider addressing weak passwords and reuse.")
    elif score >= 40:
        recommendations.append("Fair security. Prioritize strengthening passwords and eliminating reuse.")
    else:
        recommendations.append("Poor security. Immediate action required to improve password quality.")
    
    result = {
        "score": score,
        "factors": factors,
        "recommendations": recommendations,
    }
    
    logger.info(f"Security health score calculated: {score}/100.")
    return result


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
