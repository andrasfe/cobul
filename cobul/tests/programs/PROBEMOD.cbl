       IDENTIFICATION DIVISION.
       PROGRAM-ID. PROBEMOD.
      * A number with a check digit, worked out with a remainder, and a
      * score worked out from another number, each tested for one value.
      * Moving a number one step at a time changes a remainder in jumps.
      * For the tests of direct.py: the decision's probe (-fcobul-probes)
      * tries every value the number can have, in a copy stopped where
      * the paragraph begins, and the one that is right is run whole.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-REC.
           05 IN-ACCOUNT       PIC 9(4).
           05 IN-POINTS        PIC 9(3).
       01  WS-CHECK            PIC 9(4).
       01  WS-SCORE            PIC 9(6).
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT IN-REC
           PERFORM CHECK-PARA
           STOP RUN.
       CHECK-PARA.
           COMPUTE WS-CHECK = FUNCTION MOD (IN-ACCOUNT * 7 + 3, 97)
           IF WS-CHECK = 41
              DISPLAY 'THE CHECK DIGIT IS RIGHT'
              COMPUTE WS-SCORE = (IN-POINTS * 13) / 7
              IF WS-SCORE = 1101
                 DISPLAY 'THE SCORE IS EXACT'
              END-IF
           END-IF.
