import httpx
import pytest
import respx

from monitor.notificar import ErroEnvio, Telegram, criar_notificador

URL = "https://api.telegram.org/botTOKEN123/sendMessage"


@respx.mock
def test_envia_texto_para_o_chat():
    rota = respx.post(URL).mock(return_value=httpx.Response(200, json={"ok": True}))
    Telegram("TOKEN123", "42").enviar("🔔 Abaixo do seu alvo!")
    corpo = rota.calls[0].request.content.decode()
    assert '"chat_id": "42"' in corpo or '"chat_id":"42"' in corpo
    assert "Abaixo do seu alvo" in corpo


@respx.mock
def test_mensagem_longa_vai_em_varias_partes():
    rota = respx.post(URL).mock(return_value=httpx.Response(200, json={"ok": True}))
    Telegram("TOKEN123", "42").enviar("linha\n" * 2000)   # ~10 mil caracteres
    assert rota.call_count >= 3


@respx.mock
def test_recusa_vira_erro_com_motivo():
    respx.post(URL).mock(return_value=httpx.Response(400, json={"description": "chat not found"}))
    with pytest.raises(ErroEnvio, match="chat not found"):
        Telegram("TOKEN123", "42").enviar("oi")


@respx.mock
def test_erro_de_rede_nao_vaza_o_token():
    respx.post(URL).mock(side_effect=httpx.ConnectTimeout("timeout"))
    with pytest.raises(ErroEnvio) as e:
        Telegram("TOKEN123", "42", pausa=lambda s: None).enviar("oi")
    assert "TOKEN123" not in str(e.value)


@respx.mock
def test_tenta_de_novo_quando_a_conexao_falha_uma_vez():
    rota = respx.post(URL).mock(side_effect=[httpx.ConnectError("x"), httpx.Response(200, json={"ok": True})])
    Telegram("TOKEN123", "42", pausa=lambda s: None).enviar("oi")
    assert rota.call_count == 2


@respx.mock
def test_desiste_depois_de_3_tentativas():
    rota = respx.post(URL).mock(side_effect=httpx.ConnectError("x"))
    with pytest.raises(ErroEnvio):
        Telegram("TOKEN123", "42", pausa=lambda s: None).enviar("oi")
    assert rota.call_count == 3


@respx.mock
def test_erro_do_cliente_nao_repete():
    rota = respx.post(URL).mock(return_value=httpx.Response(400, json={"description": "bad"}))
    with pytest.raises(ErroEnvio):
        Telegram("TOKEN123", "42", pausa=lambda s: None).enviar("oi")
    assert rota.call_count == 1


def test_sem_configuracao_nao_cria_notificador(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert criar_notificador() is None
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    assert criar_notificador() is not None
