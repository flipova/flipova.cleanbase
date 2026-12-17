from effaceur import cli


def test_cli_flow(tmp_path, monkeypatch, imap_server, smtp_server, capsys):
    monkeypatch.setenv("EFFACEUR_HOME", str(tmp_path))
    monkeypatch.setenv("EFFACEUR_PASSWORD", "motdepasse-cli")
    monkeypatch.setenv("EFFACEUR_MAIL_PASSWORD", imap_server["password"])
    cli.main(["init"])
    cli.main(["compte-ajout", "demouser@example.com", "--imap", f"127.0.0.1:{imap_server['port']}",
              "--smtp", f"127.0.0.1:{smtp_server['port']}", "--utilisateur", "demouser", "--securite", "none"])
    cli.main(["analyser"])
    cli.main(["stats"])
    cli.main(["expediteurs", "-n", "5"])
    cli.main(["nettoyer", "trash", "--domaine", "exemple.net"])          # simulation
    cli.main(["profil", "--nom", "Marie Dupont", "--email", "demouser@example.com"])
    cli.main(["courtiers", "--compte", "1"])
    cli.main(["decouverte"])
    out = capsys.readouterr().out
    assert "Connexion OK" in out
    assert "SIMULATION : 1 message(s)" in out
    assert "demande(s) créée(s)" in out
