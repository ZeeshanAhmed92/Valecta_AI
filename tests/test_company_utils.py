from types import SimpleNamespace

from utils import company_utils


def test_company_crud_roundtrip(tmp_path, monkeypatch):
    companies_file = tmp_path / "companies.json"
    monkeypatch.setattr(company_utils, "PATHS", SimpleNamespace(companies_file=companies_file))

    data = {"Acme": ["Alice", "Bob"], "Beta": []}
    company_utils.save_companies(data)

    loaded = company_utils.load_companies()
    assert loaded == data

    company_utils.delete_contributor(loaded, "Acme", "Bob")
    assert loaded["Acme"] == ["Alice"]

    company_utils.delete_company(loaded, "Beta")
    assert "Beta" not in loaded

    company_utils.save_companies(loaded)
    assert company_utils.load_companies() == {"Acme": ["Alice"]}

