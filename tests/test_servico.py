import json
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from app.servico import (SituacaoSaude, data_referencia, iniciar_health, proxima_execucao,
                         proxima_tentativa)

TZ = ZoneInfo("America/Rio_Branco")


def test_antes_do_horario_roda_hoje():
    assert proxima_execucao(datetime(2026, 12, 2, 3, 0, tzinfo=TZ), time(5, 0)) == datetime(2026, 12, 2, 5, 0, tzinfo=TZ)


def test_depois_do_horario_roda_amanha():
    assert proxima_execucao(datetime(2026, 12, 2, 5, 0, tzinfo=TZ), time(5, 0)) == datetime(2026, 12, 3, 5, 0, tzinfo=TZ)


def test_saude_sem_ciclo_e_ok():
    s = SituacaoSaude(simulando=True)
    status, corpo = s.responder()
    assert status == 200
    assert corpo == {"ok": True, "ultimo_ciclo": None, "simulando": True}


def test_saude_ciclo_com_sucesso_e_com_falha():
    s = SituacaoSaude(simulando=False)
    agora = datetime(2026, 12, 2, 5, 0, tzinfo=TZ)
    s.registrar(True, agora)
    status, corpo = s.responder()
    assert status == 200 and corpo["ultimo_ciclo"] == agora.isoformat()
    s.registrar(False, agora)
    status, corpo = s.responder()
    assert status == 503 and corpo["ok"] is False
    s.registrar(True, agora)
    assert s.responder()[0] == 200


def test_health_http_responde_json_e_503():
    s = SituacaoSaude(simulando=True)
    servidor = iniciar_health(s, porta=0)
    porta = servidor.server_address[1]
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{porta}/health")
        assert r.status == 200 and json.load(r)["ok"] is True
        s.registrar(False, datetime(2026, 12, 2, 5, 0, tzinfo=TZ))
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{porta}/health")
            assert False, "esperava 503"
        except urllib.error.HTTPError as e:
            assert e.code == 503
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_log_nao_expoe_httpx_em_info():
    import logging
    from app.registro_log import configurar_log
    configurar_log()
    for nome in ("httpx", "httpcore"):
        assert not logging.getLogger(nome).isEnabledFor(logging.INFO)


def test_servico_configuracao_invalida_sai_com_codigo_2(monkeypatch, capsys):
    import pytest
    from app import servico
    for v in ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN", "WEBJASPER_CNPJ"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(SystemExit) as e:
        servico.main()
    assert e.value.code == 2
    assert "Variável" in capsys.readouterr().err


def test_data_referencia_antes_e_depois_do_horario():
    assert data_referencia(datetime(2026, 12, 2, 4, 59, tzinfo=TZ), time(5, 0)) == date(2026, 12, 1)
    assert data_referencia(datetime(2026, 12, 2, 5, 0, tzinfo=TZ), time(5, 0)) == date(2026, 12, 2)


def test_proxima_tentativa_apos_falha_e_apos_sucesso():
    agora = datetime(2026, 12, 2, 10, 30, tzinfo=TZ)
    assert proxima_tentativa(agora, time(5, 0), False) == datetime(2026, 12, 2, 11, 30, tzinfo=TZ)
    assert proxima_tentativa(agora, time(5, 0), True) == datetime(2026, 12, 3, 5, 0, tzinfo=TZ)


def test_resumo_erro_com_codigo_oracle(monkeypatch):
    import oracledb
    from app.registro_log import resumo_erro

    class FakeErro(oracledb.Error):
        pass

    class Info:
        full_code = "ORA-12541"
        message = "mensagem com segredo"

    assert resumo_erro(FakeErro(Info())) == "FakeErro ORA-12541"
    assert "segredo" not in resumo_erro(FakeErro(Info()))
    assert resumo_erro(RuntimeError("x")) == "RuntimeError"
