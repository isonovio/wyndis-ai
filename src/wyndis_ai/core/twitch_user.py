import msgspec


class TwitchUser(msgspec.Struct, frozen=True):
    """`id` stays the same when the account is renamed, `name` is the login and `display_name` is shown in chat."""

    id: str
    name: str
    display_name: str
