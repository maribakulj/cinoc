import sys, runpy
args = sys.argv[1:]
sys.argv = [sys.argv[0]]
sys.path.insert(0, "/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad/revue-1ab-3"); sys.path.insert(0, "/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad/revue-1ab-4")
import r12_macro_comparaison  # importé sur argv vide : n'exécute rien
sys.argv = ["r13"] + args
runpy.run_path("/tmp/claude-0/-home-user-cinoc/ba51ebd3-028f-5e81-8193-80881c86be9f/scratchpad/revue-2/r13b.py", run_name="__main__")
