       IDENTIFICATION DIVISION.
       PROGRAM-ID. PROBETAG.
      * A tag of two characters, turned round and changed letter for
      * letter before it is tested for one value.  For the tests of
      * direct.py: what the decision compares is no copy of what was
      * read, so no value is known for it; the decision's probe
      * (-fcobul-probes) tries every value the tag can have, in a copy
      * stopped where the paragraph begins, without running the program.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-REC.
           05 IN-TAG           PIC X(2).
           05 IN-REST          PIC X(6).
       01  WS-TAG              PIC X(2).
       PROCEDURE DIVISION.
       MAIN-PARA.
           ACCEPT IN-REC
           PERFORM TAG-PARA
           STOP RUN.
       TAG-PARA.
           MOVE FUNCTION REVERSE (IN-TAG) TO WS-TAG
           INSPECT WS-TAG CONVERTING 'ABCDEFGHIJ' TO '0123456789'
           IF WS-TAG = 'Q7'
              DISPLAY 'THE TAG IS RIGHT'
           END-IF.
