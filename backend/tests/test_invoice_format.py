import base64

from tests.test_api import client  # noqa: F401
from tests.test_roles_lock import _member

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 100).decode()


def test_defaults_until_set_and_settings_save_does_not_reset_it(client):
    fmt = client.get("/api/business").json()["invoice_format"]
    assert fmt["template"] == "classic" and fmt["title"] == "Tax Invoice" and fmt["show_hsn"] is True

    r = client.put(
        "/api/business/invoice-format",
        json={
            "template": "modern",
            "accent": "#0f766e",
            "logo": PNG,
            "upi_id": "shop@okicici",
            "copies": 3,
            "show_hsn": False,
            "footer": "  Thank you!  ",
        },
    )
    assert r.status_code == 200, r.text
    fmt = r.json()["invoice_format"]
    assert (fmt["template"], fmt["accent"], fmt["copies"], fmt["footer"], fmt["show_hsn"]) == (
        "modern",
        "#0f766e",
        3,
        "Thank you!",
        False,
    )
    assert fmt["logo"] == PNG

    # Saving the main settings form leaves the format alone.
    biz = client.get("/api/business").json()
    client.put(
        "/api/business", json={k: biz[k] for k in ("name", "sale_prefix", "estimate_prefix", "purchase_prefix")}
    ).raise_for_status()
    assert client.get("/api/business").json()["invoice_format"]["template"] == "modern"

    # The audit log notes the change without copying the image into it.
    entries = client.get("/api/audit", params={"entity_type": "business"}).json()["items"]
    before, after = next(e["changes"]["invoice_format"] for e in entries if "invoice_format" in e["changes"])
    assert before is None and "modern layout" in after and "logo set" in after and "base64" not in after


def test_bad_values_are_refused(client):
    for bad in (
        {"accent": "red"},
        {"template": "fancy"},
        {"logo": "data:text/html;base64,PHNjcmlwdD4="},  # not an image
        {"logo": "data:image/png;base64," + "A" * 400_001},  # too large
        {"upi_id": "not a upi id"},
        {"copies": 5},
    ):
        assert client.put("/api/business/invoice-format", json=bad).status_code == 422, bad


def test_only_settings_editors_can_change_it(client):
    staff = _member(client, "staff")
    assert staff.put("/api/business/invoice-format", json={"template": "compact"}).status_code == 403
    assert staff.get("/api/business").json()["invoice_format"]["template"] == "classic"  # but everyone prints with it
