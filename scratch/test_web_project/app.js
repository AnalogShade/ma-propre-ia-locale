document.addEventListener('DOMContentLoaded', () => {
    const taskInput = document.getElementById('taskInput');
    const addButton = document.getElementById('addButton');
    const taskList = document.getElementById('taskList');

    // Fonction pour ajouter une tâche
    const addTask = () => {
        const taskText = taskInput.value.trim();

        if (taskText === '') {
            alert('Veuillez entrer une tâche !');
            return;
        }

        if (taskText.length < 3) {
            alert('La tâche doit contenir au moins 3 caractères');
            return;
        }

        // Création de l'élément <li>
        const listItem = document.createElement('li');
        listItem.innerHTML = `
            <span class="task-text">${taskText}</span>
            <button class="delete-btn">Supprimer</button>
        `;

        // Ajout de l'écouteur pour basculer l'état de complétion
        listItem.querySelector('.task-text').addEventListener('click', () => {
            listItem.classList.toggle('completed');
        });

        // Ajout de l'écouteur pour supprimer la tâche
        listItem.querySelector('.delete-btn').addEventListener('click', (event) => {
            // Empêche la propagation pour éviter de déclencher l'événement de clic sur le <span>
            event.stopPropagation(); 
            taskList.removeChild(listItem);
        });

        taskList.appendChild(listItem);
        
        // Vider le champ de saisie
        taskInput.value = '';
    };

    // Événement pour l'ajout au clic sur le bouton
    addButton.addEventListener('click', addTask);

    // Événement pour l'ajout au press de la touche Entrée dans le champ
    taskInput.addEventListener('keypress', (event) => {
        if (event.key === 'Enter') {
            addTask();
        }
    });
});