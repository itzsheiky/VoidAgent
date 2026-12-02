from voidagent.memory.store import ConversationStore
from voidagent import preferences
import pytest


def test_conversation_search_pin_and_history(tmp_path):
    store=ConversationStore(tmp_path/'history.sqlite3')
    store.add('first','user','Build a Python project')
    store.add('first','assistant','A suggestion, not an executed build')
    store.add('second','user','Research quantum computing')
    assert store.conversations('Python')[0]['session']=='first'
    store.pin('first',True)
    assert store.conversations()[0]['session']=='first'
    assert store.conversations()[0]['pinned'] is True
    assert len(store.history('first'))==2
    store.pin('first',False)
    assert not store.conversations('Python')[0]['pinned']


def test_branching_older_chat_turn_preserves_original(tmp_path):
    store = ConversationStore(tmp_path / 'history.sqlite3')
    for role, content in [('user', 'First prompt'), ('assistant', 'First answer'),
                          ('user', 'Second prompt'), ('assistant', 'Second answer'),
                          ('user', 'Third prompt'), ('assistant', 'Third answer')]:
        store.add('original', role, content)
    original = store.history('original', include_ids=True)

    edited = store.branch_before_turn('original', original[2]['id'])
    assert edited['prompt'] == 'Second prompt'
    assert edited['copied_messages'] == 2
    assert store.history(edited['session']) == [
        {'role': 'user', 'content': 'First prompt'},
        {'role': 'assistant', 'content': 'First answer'},
    ]

    regenerated = store.branch_before_turn('original', original[3]['id'])
    assert regenerated['prompt'] == 'Second prompt'
    assert store.history(regenerated['session']) == store.history(edited['session'])
    assert store.history('original', include_ids=True) == original

    with pytest.raises(ValueError, match='does not belong'):
        store.branch_before_turn(edited['session'], original[3]['id'])


def test_appearance_preferences_persist(tmp_path):
    preferences.save(tmp_path,{'theme':'Frosted Silver','font_size':16,'sidebar_visible':False})
    preferences.save(tmp_path,{'glass_opacity':.7})
    saved=preferences.load(tmp_path)
    assert saved['theme']=='Frosted Silver'
    assert saved['font_size']==16
    assert saved['glass_opacity']==.7
    assert saved['sidebar_visible'] is False
