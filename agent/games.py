"""Game registry shared by the agent, the trial runner and the human-study tools."""

GAMES = {
    "water-sort": {
        "title": "Water Sort",
        "path": "games/water-sort/{version}/index.html",
        "modification": "Selected tube made much more obvious (thick yellow outline, tint, pulsing glow).",
    },
    "gem-match": {
        "title": "Gem Match",
        "path": "games/gem-match/{version}/index.html",
        "modification": "Players get 30 moves per board instead of 20.",
    },
    "2048": {
        "title": "2048",
        "path": "games/2048/{version}/index.html",
        "modification": "Short 'How to play' line replaced by a numbered explanation with a worked merge example.",
    },
    "retroban": {
        "title": "Retroban (Sokoban)",
        "path": "games/retroban/{version}/index.html",
        "modification": "Revised instructions with a sprite legend, shown on the start screen and in the help dialog.",
    },
}

VERSIONS = ("original", "modified")
