"""Fixed session-local Board slots; never interpret a media ID as a Board ID."""
BOARD_IDS = tuple(range(1, 6))

def board_id(value=1):
    if type(value) is not int or value not in BOARD_IDS:
        raise ValueError('board_id must be an integer from 1 to 5')
    return value
