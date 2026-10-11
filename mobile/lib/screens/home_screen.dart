import 'package:flutter/material.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Text(
                  'Way',
                  style: TextStyle(
                    fontSize: 40,
                    fontFamily: 'Lexend',
                    fontWeight: FontWeight.bold,
                    color: const Color.fromRGBO(23, 76, 58, 1),
                  ),
                ),
                Text(
                  'Go',
                  style: TextStyle(
                    fontSize: 40,
                    fontFamily: 'Lexend',
                    fontWeight: FontWeight.bold,
                    color: const Color.fromRGBO(71, 172, 58, 1),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              'Elige tu camino más sostenible',
              style: TextStyle(
                fontSize: 20,
                fontFamily: 'Inter',
                color: const Color.fromRGBO(107, 114, 128, 1),
              ),
            ),
            const SizedBox(height: 20),
            SizedBox(
              width: 327,
              height: 56,
              child: ElevatedButton(
                onPressed: () {},
                style: ElevatedButton.styleFrom(
                  backgroundColor: const Color.fromRGBO(23, 76, 58, 1),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(16),
                  ),
                ),
                child: const Text(
                  'Log in',
                  style: TextStyle(
                    fontSize: 16,
                    fontFamily: 'Inter',
                    color: Colors.white,
                  ),
                ),
              ),
            ),
            const SizedBox(height: 20),
            SizedBox(
              width: 327,
              height: 56,
              child: ElevatedButton(
                onPressed: () {},
                style: ElevatedButton.styleFrom(
                  backgroundColor: Colors.white,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(16),
                  ),
                ),
                child: const Text(
                  'Register',
                  style: TextStyle(
                    fontSize: 16,
                    fontFamily: 'Inter',
                    color: Colors.black,
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
