# Configurer OAuth (facultatif)

Effaceur n'embarque aucun identifiant d'application : c'est toi qui crées le tien, gratuitement. Les identifiants restent dans le coffre chiffré.

## Gmail

Le plus simple est le **mot de passe d'application** : Compte Google → Sécurité → Validation en deux étapes → *Mots de passe des applications*. Tu le colles dans Effaceur avec le mode de connexion « Mot de passe ».

Pour utiliser OAuth à la place :

1. Va sur https://console.cloud.google.com/ et crée un projet.
2. *API et services → Bibliothèque* : active **Gmail API**.
3. *Écran de consentement OAuth* :
   - type « Externe », application en mode **Test** ;
   - ajoute ton adresse dans *Utilisateurs test* ;
   - ajoute le scope `https://mail.google.com/`.
4. *Identifiants → Créer → ID client OAuth*, type **Application de bureau**. Copie le `client_id` et le `client_secret`.
5. Dans Effaceur : Réglages → OAuth, colle les deux valeurs et enregistre.
6. Modifie la boîte Gmail, choisis « OAuth Google », puis enregistre. Le navigateur s'ouvre pour autoriser l'accès, et Effaceur reçoit le jeton sur `127.0.0.1`.

En mode Test, Google peut redemander l'autorisation tous les 7 jours. Le mot de passe d'application n'a pas cette contrainte.

## Outlook / Hotmail / Live (obligatoire pour les comptes personnels)

1. Va sur https://entra.microsoft.com/ → *Applications → Inscriptions d'applications → Nouvelle inscription*.
   - Types de comptes : **Comptes dans un annuaire organisationnel et comptes Microsoft personnels**.
   - URI de redirection : aucune.
2. Dans *Authentification* :
   - mets **Autoriser les flux de clients publics** sur **Oui** ;
   - enregistre.
3. Dans *Autorisations d'API → Ajouter → API utilisées par mon organisation*, cherche **Office 365 Exchange Online**, puis *Autorisations déléguées* :
   - `IMAP.AccessAsUser.All` ;
   - `SMTP.Send`.

   Ajoute aussi `offline_access` (Microsoft Graph).
4. Copie l'**ID d'application (client)**.
5. Dans Effaceur : Réglages → OAuth → « Microsoft client_id ».
6. Ajoute la boîte Outlook avec la connexion « OAuth Microsoft ». Effaceur affiche un code à saisir sur https://microsoft.com/devicelogin.

## Que se passe-t-il ensuite ?

Les jetons sont rafraîchis automatiquement. Pour révoquer l'accès :
- Google : https://myaccount.google.com/permissions
- Microsoft : https://account.live.com/consent/Manage
