"""Which games a club plays: each its own switch, and all off to start with. The site (Club settings → Games) and the
bot's own menu (/club, Club settings, Games) show and change the same ones, from here."""

COLUMNS = {                                     # Group's column: (its name, what it is)
    'puzzle_enabled': ("Today's puzzle", 'One a day, the same for everybody: Deep cuts, Four reels, or a run of Higher or lower.'),
    'trivia_enabled': ('Question of the day', "One a day, the same for everyone, from trivia and any other game that's on."),
    'trivia_anytime': ('Trivia anytime', 'More questions whenever somebody likes, at any level.'),
    'bingo_enabled': ('Bingo', 'A 3×3 card a month for the whole club, filled in by check-ins.'),
    'challenges_enabled': ('Challenges', 'Members play each other in the games that are on. Tournaments too.'),
}
QUIZZES = {                                     # quizzes.GAMES, in fewer words
    'higher_lower': 'Did the next film come out before or after? Keep the streak going.',
    'who_said': 'A line, and which character says it. Or finish the line.',
    'still': 'From a still, close up; or its cast, a blurred poster, or a corner of five stills.',
    'reviews': 'Name the film from a line of a review.',
    'emoji': "A film's story in emojis: which film is it?",
}


def rows(group):
    """[{key, label, about, on}], in the order they're listed."""
    import quizzes
    on = quizzes.switches(group)
    first, last = list(COLUMNS)[:-1], list(COLUMNS)[-1:]
    of = lambda keys: [{'key': k, 'label': COLUMNS[k][0], 'about': COLUMNS[k][1], 'on': bool(getattr(group, k))} for k in keys]
    return [*of(first), *({'key': k, 'label': quizzes.GAMES[k][0], 'about': about, 'on': on[k]} for k, about in QUIZZES.items()), *of(last)]


def choose(group, values):
    """Turn some of them on or off ({key: bool}); anything else in there is left alone. The caller commits."""
    import quizzes
    for column in COLUMNS:
        if isinstance(values.get(column), bool):
            setattr(group, column, values[column])
    quizzes.set_switches(group, values)


def asked_about(group, kind):
    """Whether the question of the day may be of this kind: one that's a game of its own (a still, an emoji plot) only
    while the club has that game on."""
    import quizzes
    return kind not in quizzes.GAMES or quizzes.on(group, kind)
