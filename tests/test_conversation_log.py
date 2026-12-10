from fusionvrm.realtime.conversation_log import ConversationLog


def test_interleaved_responses():
    log=ConversationLog()
    log.append_user('hello')
    log.delta('one','')
    log.delta('one','   ')
    assert log.toPlainText()=='User：hello'
    log.delta('one','first')
    log.append_user('next')
    log.delta('two','second')
    log.delta('one',' answer')
    assert log.toPlainText()=='User：hello\n\nAI：first answer\n\nUser：next\n\nAI：second'


def test_clear_and_limit():
    log=ConversationLog(limit=2)
    for i in range(3):log.append_user(str(i))
    assert log.toPlainText()=='User：1\n\nUser：2'
    rev=log.revision
    log.clear()
    assert log.toPlainText()=='' and log.revision>rev
