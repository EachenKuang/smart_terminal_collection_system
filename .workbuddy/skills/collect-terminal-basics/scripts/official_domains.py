"""Load and match the curated China official-domain registry."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

ALLOWED_ROLES = {"product", "store", "launch", "support"}


def normalize_brand(value: Any) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(value or "").casefold())


def path_matches(path: str, prefixes: list[str]) -> bool:
    """Match a URL path to a segment boundary, so /cn does not accept /cn-fake."""
    normalized_path = path or "/"
    for prefix in prefixes:
        normalized_prefix = prefix.rstrip("/") or "/"
        if normalized_path == normalized_prefix or normalized_path.startswith(normalized_prefix + "/"):
            return True
    return False


def load_registry(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if payload.get("contract_version") != "1.0" or not isinstance(payload.get("brands"), list):
        raise SystemExit(f"Invalid official-domain registry: {path}")
    brands = payload["brands"]
    expected_count = payload.get("coverage", {}).get("registered_brand_count")
    if expected_count is not None and expected_count != len(brands):
        raise SystemExit(f"Official-domain registry count mismatch: declared {expected_count}, found {len(brands)}")
    seen_keys: set[str] = set()
    alias_owners: dict[str, str] = {}
    for item in brands:
        brand_key = str(item.get("brand_key") or "").strip()
        if not brand_key or brand_key in seen_keys:
            raise SystemExit(f"Invalid or duplicate official-domain brand_key: {brand_key!r}")
        seen_keys.add(brand_key)
        aliases = [brand_key, item.get("display_name"), *item.get("aliases", [])]
        for alias in aliases:
            normalized = normalize_brand(alias)
            if not normalized:
                raise SystemExit(f"Empty official-domain alias for {brand_key}")
            previous = alias_owners.get(normalized)
            if previous and previous != brand_key:
                raise SystemExit(f"Official-domain alias {alias!r} belongs to both {previous} and {brand_key}")
            alias_owners[normalized] = brand_key
        sites = item.get("official_sites")
        if not isinstance(sites, list) or not sites:
            raise SystemExit(f"Official-domain brand {brand_key} requires at least one site")
        for site in sites:
            host = str(site.get("host") or "").lower().rstrip(".")
            parsed = urlparse(str(site.get("base_url") or ""))
            roles = set(site.get("roles", []))
            prefixes = site.get("path_prefixes", [])
            if parsed.scheme != "https" or not parsed.hostname or not host_matches(parsed.hostname, host):
                raise SystemExit(f"Invalid official-domain base URL for {brand_key}: {site.get('base_url')!r}")
            if not isinstance(prefixes, list) or any(
                not isinstance(prefix, str) or not prefix.startswith("/") for prefix in prefixes
            ):
                raise SystemExit(f"Invalid official-domain path prefixes for {brand_key}: {prefixes!r}")
            if prefixes and not path_matches(parsed.path, prefixes):
                raise SystemExit(f"Official-domain base URL is outside its path prefixes for {brand_key}")
            if not roles or not roles <= ALLOWED_ROLES:
                raise SystemExit(f"Invalid official-domain roles for {brand_key}: {sorted(roles)}")
    return payload


def resolve_brand(registry: dict[str, Any], brand: Any) -> Optional[dict[str, Any]]:
    target = normalize_brand(brand)
    for item in registry.get("brands", []):
        aliases = [item.get("brand_key"), item.get("display_name"), *item.get("aliases", [])]
        if target and target in {normalize_brand(alias) for alias in aliases}:
            return item
    return None


def host_matches(host: str, registered_host: str) -> bool:
    host = host.lower().rstrip(".")
    registered_host = registered_host.lower().rstrip(".")
    return bool(registered_host) and (host == registered_host or host.endswith("." + registered_host))


def official_url_match(
    registry: dict[str, Any], brand: Any, url: Any, allowed_roles: set[str]
) -> Optional[bool]:
    """Return None for an unregistered brand, otherwise whether URL matches an allowed official site."""
    brand_entry = resolve_brand(registry, brand)
    if brand_entry is None:
        return None
    parsed = urlparse(str(url or ""))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    for site in brand_entry.get("official_sites", []):
        roles = set(site.get("roles", []))
        prefixes = site.get("path_prefixes", [])
        if (
            roles & allowed_roles
            and host_matches(parsed.hostname, str(site.get("host") or ""))
            and (not prefixes or path_matches(parsed.path, prefixes))
        ):
            return True
    return False
