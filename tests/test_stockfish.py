import chess
import chess.engine

engine_path = r"C:\Users\Настя\Desktop\Learning\AI-agents-YL\ai-agent-chess-trainer\stockfish-windows-x86-64-universal\stockfish\stockfish-windows-x86-64-universal.exe"

engine = chess.engine.SimpleEngine.popen_uci(engine_path) 

board = chess.Board()

# - создаёт шахматную доску;
# - передаёт позицию движку на анализ;
# - выводит лучший ход и оценку;
# - закрывает движок через engine.quit().
# Подсказка: изучи методы engine.analyse() и engine.play() в документации:

engine.quit()