const axios = require('axios');

async function fetchUserData(userId) {
    try {
        const response = await axios.get("https://api.example.com/users/" + userId);
        return response.data;
    } catch (err) {
        console.error("Erreur de récupération :", err);
        return { error: true, message: err.message };
    }
}
