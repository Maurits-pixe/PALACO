"""GO-20 v81: canonical constitutional trust manifest and unified entry point.

The manifest commits to every input of v80, not merely its terminal verdict.
The caller must obtain the manifest digest and policy floor independently.
Offline validation never grants authorization.
"""
from pr_audit_integrity import canonical_hash, is_hex
from pr_governance_hardening import validate_shape
from pr_integrated_attestation_succession import assess as assess_v80
from pr_publication_continuity import FIELDS as PUBLICATION_FIELDS

SCHEMA = "palaco.go20-constitutional-trust-manifest.v1"
POLICY_VERSION = 81
INPUTS = (
    "left",
    "left_pin",
    "right",
    "right_pin",
    "head",
    "receipts",
    "trust",
    "custody_pin",
    "history",
    "succession_pin",
    "integration_pin",
    "bindings",
    "epoch_pin",
    "claims",
    "temporal_trust",
    "temporal_pin",
    "temporal_history",
    "temporal_succession_pin",
    "combined_pin",
    "windows",
    "window_pin",
    "checkpoint_left",
    "checkpoint_right",
    "observers",
    "checkpoint_pin",
    "observer_history",
    "observer_succession_pin",
    "observer_pin",
    "epoch_bindings",
    "observer_epoch_pin",
    "view_a",
    "view_b",
    "attestors",
    "pin",
    "attestation_history",
    "attestation_succession_pin",
    "authority_pin",
)
ROLES = {
    "custody": "trust",
    "witness": "history",
    "temporal": "temporal_history",
    "observer": "observer_history",
    "attestation": "attestation_history",
}


def verdict(errors):
    return {"schema": "palaco.go20-constitutional-trust-verdict.v1",
            "constitutional_evidence_valid": not errors,
            "policy_version": POLICY_VERSION, "errors": errors,
            "decision": "HOLD", "authorization": "DENY",
            "trusted_time_verified": False, "global_non_equivocation_verified": False,
            "external_authority_verified": False, "merge_authorized": False,
            "deployment_authorized": False}


def validate_publication_view(view):
    """Preserve v65's bounded round/component structure before hashing."""
    if type(view) is not dict or set(view) != {"schema", "rounds"}:
        raise ValueError("invalid_publication_envelope")
    validate_shape(view["schema"])
    rounds = view["rounds"]
    if type(rounds) is not list or not 1 <= len(rounds) <= 4:
        raise ValueError("invalid_publication_rounds")
    for record in rounds:
        if type(record) is not dict or set(record) != {"round", "previous_sha256", "evidence"}:
            raise ValueError("invalid_publication_record")
        validate_shape(record["round"])
        validate_shape(record["previous_sha256"])
        evidence = record["evidence"]
        if type(evidence) is not dict or set(evidence) != PUBLICATION_FIELDS:
            raise ValueError("invalid_publication_components")
        for component in evidence.values():
            validate_shape(component)


def assess(bundle, manifest, external_pin):
    try:
        for obj in (manifest, external_pin):
            validate_shape(obj)
        if (type(external_pin) is not dict or set(external_pin) != {
                "manifest_sha256", "minimum_policy_version"}
                or not is_hex(external_pin["manifest_sha256"], 64)
                or type(external_pin["minimum_policy_version"]) is not int
                or not 1 <= external_pin["minimum_policy_version"] <= POLICY_VERSION):
            return verdict(["invalid_constitutional_pin_or_policy_floor"])
        if (type(bundle) is not dict or set(bundle) != set(INPUTS)):
            return verdict(["incomplete_or_unknown_evidence_inputs"])
        # Each of the fixed 37 documents retains its original bounded shape.
        # A composite wrapper must not impose a second, smaller aggregate limit.
        for name in INPUTS:
            if name in ("left", "right"):
                validate_publication_view(bundle[name])
            else:
                validate_shape(bundle[name])
        if (type(manifest) is not dict or set(manifest) != {
                "schema", "repository", "policy_version", "decision",
                "authorization", "input_sha256", "role_sha256"}
                or manifest["schema"] != SCHEMA
                or manifest["repository"] != "Maurits-pixe/PALACO"
                or type(manifest["policy_version"]) is not int
                or manifest["policy_version"] != POLICY_VERSION
                or manifest["decision"] != "HOLD"
                or manifest["authorization"] != "DENY"):
            return verdict(["invalid_constitutional_manifest"])
        if canonical_hash(manifest) != external_pin["manifest_sha256"]:
            return verdict(["constitutional_manifest_anchor_mismatch"])
        hashes = manifest["input_sha256"]
        if (type(hashes) is not dict or set(hashes) != set(INPUTS)
                or not all(is_hex(v, 64) for v in hashes.values())):
            return verdict(["invalid_manifest_input_coverage"])
        for name in INPUTS:
            if canonical_hash(bundle[name]) != hashes[name]:
                return verdict(["manifest_input_mismatch:" + name])
        role_hashes = manifest["role_sha256"]
        if (type(role_hashes) is not dict or set(role_hashes) != set(ROLES)
                or not all(is_hex(v, 64) for v in role_hashes.values())):
            return verdict(["invalid_manifest_role_coverage"])
        for role, name in ROLES.items():
            obj = bundle[name]
            terminal = obj if role == "custody" else obj["entries"][-1]["register"]
            if canonical_hash(terminal) != role_hashes[role]:
                return verdict(["manifest_role_mismatch:" + role])
        prior = assess_v80(**{name: bundle[name] for name in INPUTS})
        if (type(prior) is not dict
                or prior.get("integrated_attestation_evidence_valid") is not True
                or prior.get("decision") != "HOLD"
                or prior.get("authorization") != "DENY"
                or any(prior.get(flag) is not False for flag in (
                    "trusted_time_verified", "global_non_equivocation_verified",
                    "external_authority_verified", "merge_authorized",
                    "deployment_authorized"))):
            return verdict(["v80_reverification_failed"])
        return verdict([])
    except (ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError, MemoryError):
        return verdict(["malformed_constitutional_evidence"])
