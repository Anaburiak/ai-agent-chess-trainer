import chess.pgn

with open(
    r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\data\raw_games\b_Deep Fritz 10 - Kramnik,V (2750) [D10] Man vs Machine Bonn, Germany (2), 27.11.2006.pgn"
) as pgn:
    first_game = chess.pgn.read_game(pgn)
    game = chess.pgn.Game()

print(first_game.end())

# print(first_game.headers["White"])
# games = first_game.variations
# print(type(games[0]))
# print(games[0].board())
# print(games[0][0].ply())

# board = first_game.board()
# for move in first_game.mainline_moves():
#     board.push(move)

# print(game.errors)
# print(board)

# for node in first_game.mainline():
#     print(f"Ход: {node.move}")
#     print(f"ходы: {node.san()}")
#     print(f"Сторона: {node.board().turn}")
#     print(f"Позиция: {node.board()}")

# node.move - это объект хода (например, Move.from_uci('e2e4'))
# node.san() - если нужно в формате e4, Nf3
# child.move — объект хода (например, chess.Move).

# child.san() — ход в понятной нотации (например, Nf3).

# child.board() — текущая позиция на доске после этого хода.

# child.comment — комментарий (если он был в PGN файле после этого хода).

# child.nags — оценки хода (например, !, ?, !?).


# import chess.engine

# engine_path = r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\stockfish-windows-x86-64-universal\stockfish\stockfish-windows-x86-64-universal.exe"

# engine = chess.engine.SimpleEngine.popen_uci(engine_path)
# flag = 1

# for node in first_game.mainline():
#     # board — это доска ПОСЛЕ сделанного хода
#     board = node.board()
#     info = engine.analyse(board, chess.engine.Limit(depth=20))
#     if flag:
#         print(type(node))#.board().fen()[0:7])
#         flag = 0
#     print("Score:", info["score"])

#     # move — это ход, который привел к этой доске
#     move = node.move

#     print(f"Ход: {move}, Доска: {board.fen()}")

# board = chess.Board("r1bqkbnr/p1pp1ppp/1pn5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 4")
# info = engine.analyse(board, chess.engine.Limit(depth=20))
# print("Score:", info["score"])
# Score: PovScore(Mate(+1), WHITE)

# engine.quit()

# node.board().fen()
# board = first_game.board()
# for move_num, move in enumerate(first_game.mainline_moves()):
#     # обновляем доску ходом
#     board.push(move)
#     # Получаем объект анализа от движка и сохраняем его в переменную
#     # под названием info
#     info = engine.analyse(board, chess.engine.Limit(depth=20))
#     # если ход 0 (то есть первый ход) или ход делится на 2
#     # значит, ход сделал Белый
#     if move_num == 0 or move_num % 2 == 0:
#         # POVscore - это оценка с точки зрения черных
#         score = info['score'].black().score()
#         ...
#     else:
#         # Ход черных
#         # POVscore - это оценка с точки зрения белых
#         score = info['score'].white().score()
#     # Используем разницу между предыдущим Cp черных или белых с их
#     # текущим счетом Cp, чтобы определить, является ли это ошибкой
#     # Диапазоны ошибок (нижняя граница: потеря 3-2,5 пешек и выше)
#     # (Cp: Ошибка >= 300|250)

# if board.move_stack:
#     last_move = board.pop()      # Откатываем ход

#     print(board)                 # Выводим прошлую позицию
#     prev_fen = board.fen()       # Или сохраняем FEN

#     board.push(last_move)

# import json
# from pathlib import Path

# REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"

# REPORTS_DIR.mkdir(exist_ok=True)
# out = REPORTS_DIR / "week05_part3.json"
# out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
# print(f"Итого: документов {counter.doc_calls}, запросов {counter.query_calls}")
# print(f"Отчёт: {out.name}")
