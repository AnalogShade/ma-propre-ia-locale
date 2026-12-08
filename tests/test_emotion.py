import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import emotion_manager

def test_emotions():
    test_cases = {
        "C'est vraiment drôle haha !": "amused",
        "Je suis tellement contente de te voir !": "happy",
        "Bonjour, je suis content de te voir.": "happy",
        "Ça me fait vraiment plaisir de te voir aussi !": "happy",
        "Wow, c'est une surprise incroyable !": "surprised",
        "C'est intéressant, je vais y réfléchir.": "thoughtful",
        "Je suis désolée, c'est triste.": "sad",
        "Oh, je suis super triste que tu partes.": "sad",
        "J'ai un peu peur, je suis stressée.": "worried",
        "Le ciel est bleu aujourd'hui.": "neutral",
        "Je peux écrire un texte cohérent.": "neutral",
        "Le supermarché est au coin de la rue.": "neutral",
        "": "neutral",
    }
    for text, expected in test_cases.items():
        detected = emotion_manager.detect_emotion(text)
        assert detected == expected, text

if __name__ == "__main__":
    test_emotions()
