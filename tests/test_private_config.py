from app import create_app

def test_deployment_settings(monkeypatch, tmp_path):
    monkeypatch.setenv('DATA_DIR',str(tmp_path))
    monkeypatch.setenv('PASSKEY_HOST','ledger.example.org')
    monkeypatch.setenv('SESSION_COOKIE_NAME','local_session')
    app=create_app({'TESTING':True})
    assert app.config['PASSKEY_ORIGIN']=='https://ledger.example.org'
    assert app.config['SESSION_COOKIE_NAME']=='local_session'
    for k in ('session.key','encryption.key'):
        assert not (tmp_path/k).stat().st_mode & 0o077
    monkeypatch.delenv('PASSKEY_HOST')
    monkeypatch.delenv('SESSION_COOKIE_NAME')
    other=create_app({'TESTING':True})
    assert other.config['PASSKEY_ORIGIN']=='https://money.youdomain.com'
    assert other.config['SESSION_COOKIE_NAME']=='ledger_session'
    for key in ('SECRET_KEY','ENCRYPTION_KEY'):
        assert app.config[key]==other.config[key]
