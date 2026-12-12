function formatUser(user) {
	// Formate les données utilisateur
	const fullName = user.firstName + ' ' + user.lastName;
	const email = user.email.toLowerCase();
	return {
		name: fullName,
		email: email,
		displayName: '@' + user.firstName
	};
}
