import re

class ChatTextProcessor:
    def __init__(self, app):
        self.app = app

    def split_response(self, accumulated_text):
        # Sépare la trace de raisonnement <think>...</think> de la réponse finale propre
        if "<think>" in accumulated_text:
            parts = accumulated_text.split("<think>", 1)
            before_think = parts[0]
            rest = parts[1]
            if "</think>" in rest:
                think_parts = rest.split("</think>", 1)
                thinking_text = think_parts[0]
                final_text = before_think + think_parts[1]
            else:
                thinking_text = rest
                final_text = before_think
            return thinking_text, final_text
        else:
            return "", accumulated_text

    def clean_chat_text_blocks(self, text):
        if not text:
            return ""
        import re
        # Enlever les blocs SEARCH/REPLACE
        text = re.sub(r"<<<<<<< SEARCH.*?>>>>>>> REPLACE", "[Bloc de modification de code]", text, flags=re.DOTALL)
        # Enlever les blocs CREATE
        text = re.sub(r"<<<<<<< CREATE.*?>>>>>>> CREATE", "[Bloc de création de fichier]", text, flags=re.DOTALL)
        # Enlever les blocs EXECUTE_COMMAND
        text = re.sub(r"<<<<<<< EXECUTE_COMMAND.*?>>>>>>> EXECUTE_COMMAND", "[Bloc d'exécution de commande]", text, flags=re.DOTALL)

        # Nettoyer les lignes "FILE: ..." isolées si elles restent après la suppression des blocs
        lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("FILE:") and (stripped.endswith(".html") or stripped.endswith(".css") or stripped.endswith(".js") or stripped.endswith(".py") or stripped.endswith(".txt") or len(stripped) < 50):
                continue
            lines.append(line)
        return "\n".join(lines)
