# Message vocal du chat

Le candidat dicte son message en français ou en tunisien. Le texte transcrit s'affiche dans le champ de saisie : il le
**relit, le corrige, puis l'envoie lui-même**. Une erreur de transcription ne déclenche donc jamais une action.

## Activer

| Installation | Commande |
|---|---|
| Docker | `.\demarrer.bat -Voix` (se combine avec `-Rag` et `-Modele`) |
| Sans Docker | `cd backend && pip install -r requirements-audio.txt`, puis `STT_PROVIDER=local` dans `.env` |

- Désactivé par défaut : l'interface n'affiche alors pas le micro.
- Les modèles (environ 750 Mo à télécharger) arrivent au premier message vocal, qui est donc lent. **Avant une démo,
  dicter un message** en français et un en tunisien.
- Les navigateurs n'ouvrent le micro que sur `localhost` ou en HTTPS.
- Réglages : `STT_*` dans [`.env.example`](../.env.example). Routes : [api.md](api.md).

## Fonctionnement

1. Le navigateur enregistre (60 s au plus) et envoie le son au backend.
2. Le backend vérifie le format réel, la taille et la durée.
3. Whisper `small` reconnaît la langue et transcrit le français.
4. Si la langue est l'arabe, [`whisper-small-tunisian-derja-ct2`](https://huggingface.co/TheBiggyBang/whisper-small-tunisian-derja-ct2)
   (licence Apache 2.0, entraîné sur le corpus tunisien LinTO) transcrit à la place.
5. Le message envoyé est enregistré avec `input_mode = audio`.

**Vie privée** : avec `STT_PROVIDER=local`, la voix ne quitte pas le serveur. Ni le son ni la transcription ne sont
gardés ou écrits dans les journaux. Avec `openai`, la voix part vers le service choisi : à décider par l'équipe, en
informant les candidats.

## Qualité mesurée (1er janvier 2027)

PC portable, processeur seul. Français : 12 appels téléphoniques (MInDS-14). Tunisien : 30 phrases (LinTO, partie test).
WER = mots à corriger pour 100 mots dits ; CER = la même chose en caractères.

| Modèle | WER français | WER tunisien | CER tunisien | Temps par phrase |
|---|---|---|---|---|
| Whisper `base` | 29,8 % | 82,6 % | 46,1 % | 1,4 à 2,3 s |
| Whisper `small` | 22,3 % | 66,4 % | 30,1 % | 4 s |
| Modèle tunisien seul | 46,3 % | 22,3 % | 7,8 % | 4,5 à 5,8 s |
| **Les deux (retenu)** | **24,0 %** | **24,5 %** | **9,0 %** | **5 s** |

Mémoire : environ 750 Mo pour les deux modèles.

**À lire avec prudence** : l'échantillon est petit, et le modèle tunisien a été entraîné sur le même corpus (d'autres
enregistrements). Aucune phrase ne parle d'orientation universitaire. Il faut encore mesurer avec des voix de l'équipe :

```bash
cd backend && python ../llm-eval/voix_eval.py <dossier> --details
```

Le format du dossier est expliqué en tête de [`voix_eval.py`](../llm-eval/voix_eval.py). Ne pas mettre ces
enregistrements dans le dépôt : ce sont des voix de personnes.

## Limites

- Une transcription à la fois : plusieurs candidats qui dictent ensemble attendent leur tour.
- Le tunisien dicté est écrit en lettres arabes, jamais en Arabizi.
- L'assistant ne lit pas ses réponses à voix haute.
